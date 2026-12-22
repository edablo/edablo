#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_action_url.py -- T1956: an "Open URL" button whose address
comes from the record (field or template), optionally opening a card section.

    python3 backend/scripts/test_action_url.py
"""
import os
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from backend.scripts.skip_policy import skip_import  # noqa: E402

try:
    from fastapi import HTTPException
    from backend.action_url import resolve_url, cell_text, with_section
except Exception as exc:                                  # pragma: no cover
    skip_import("test_action_url", exc)

PASS, FAIL = [], []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS  " if cond else "FAIL  ") + name + ("" if cond else "  " + str(detail)))


def raises(fn, code):
    try:
        fn()
    except HTTPException as e:
        return e.status_code == code
    return False


T = {11324: "url do danych projektu", 9085: "Projekt", 9003: "Opis", 50: "Status"}
ROW = {"url do danych projektu": "https://northwind.example.com/panel/pg_b0fc59/r/857/33/rl_default",
       "Projekt": [{"id": 33, "value": "R14"}], "Opis": "a b/c", "Status": {"id": 7, "value": "Open"}}

check("field: the cell value is the url",
      resolve_url({"urlSource": "field", "urlFieldId": "field_11324"}, ROW, T) == ROW["url do danych projektu"])
check("field + section -> ?section=",
      resolve_url({"urlSource": "field", "urlFieldId": "field_11324", "urlSection": "sec_pj_fold"}, ROW, T)
      == ROW["url do danych projektu"] + "?section=sec_pj_fold")
check("template: a link field gives its first ROW ID",
      resolve_url({"urlSource": "template", "urlTemplate": "https://h/panel/p/r/857/{field_9085}/rl_default"}, ROW, T)
      == "https://h/panel/p/r/857/33/rl_default")
check("template: text is URL-encoded",
      resolve_url({"urlSource": "template", "urlTemplate": "https://h/s?q={field_9003}"}, ROW, T) == "https://h/s?q=a%20b%2Fc")
check("template + section joins with & when a query exists",
      resolve_url({"urlSource": "template", "urlTemplate": "https://h/s?q={field_9003}", "urlSection": "s1"}, ROW, T)
      .endswith("&section=s1"))
check("select cell -> its label", cell_text({"id": 7, "value": "Open"}) == "Open")
check("a field no longer in the table refuses 422",
      raises(lambda: resolve_url({"urlSource": "field", "urlFieldId": "field_999"}, ROW, T), 422))
check("an empty value refuses 422 (never opens about:blank)",
      raises(lambda: resolve_url({"urlSource": "field", "urlFieldId": "field_9003"}, {"Opis": ""}, T), 422))
check("a section id with odd characters refuses 400", raises(lambda: with_section("https://h/", "a b"), 400))
_ra = open(os.path.join(_ROOT, "backend", "router_actions.py")).read()
check("router: a non-static source needs a record and reads it through get_table_record",
      "A url taken from a field is only available on a record button" in _ra
      and "get_table_record(table_id=str(tid_), row_id=rid_" in _ra)
check("router: only http(s) survives for every source (check after resolve)",
      _ra.index("url = resolve_url(action, row, id_to_title)") < _ra.index("Only http(s) urls are allowed"))

print("\n%d passed, %d failed" % (len(PASS), len(FAIL)))
sys.exit(1 if FAIL else 0)
