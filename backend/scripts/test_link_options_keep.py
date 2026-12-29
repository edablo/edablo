#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2396: a `keep` id survives the LIMIT of the link options.

The form opened from a record asks for that record's name with keep=<id>. In a table of
more rows than one answer holds (2000), the row was cut off with the rest and the form
showed a chip without a name. The REAL endpoint runs here; only the database is replaced.

  python3 backend/scripts/test_link_options_keep.py
"""
import json, os, sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
os.environ.setdefault("JWT_SECRET", "x" * 40)
from backend import router_links as R  # noqa: E402

FAIL = []
ROWS = [(i, f"BK-{i:05d}") for i in range(1, 25001)]


def ok(label, cond, extra=""):
    print(("PASS  " if cond else "FAIL  ") + label + ("" if cond else f"  => {extra}"))
    if not cond:
        FAIL.append(label)


class Cur:
    """Answers the one SELECT as Postgres would: order, then limit."""
    def execute(self, sql, params=()):
        if sql.count("%s") != len(params):
            raise AssertionError(f"{sql.count('%s')} placeholders, {len(params)} params")
        order, limit = sql.split(" ORDER BY ")[1].split(" LIMIT ")
        first = set(params[-1]) if order.startswith("(id = ANY(%s)) DESC") else set()
        rows = sorted(ROWS, key=lambda r: (r[0] not in first, r[1]))[:int(limit)]
        self.rows = [(*r, "") for r in rows] if "concat_ws" in sql else rows

    def fetchall(self):
        return self.rows


class Conn:
    def cursor(self): return Cur()
    def close(self): pass


R.require_table_in_tenant = R.require_table_reachable = lambda *a, **k: None
R._pg = Conn
R.link_candidate_scope = lambda *a, **k: (5, 7, "", [])
R._ws = type("WS", (), {"picker_names_only": staticmethod(lambda *a: True), "picker_current": staticmethod(lambda c: c)})
R.row_scope_id_clause = lambda *a: (" AND id > %s", [0])
R._perm_field_blocked = lambda *a: set()
R._reader_locale = lambda r: None
R._sort_options = lambda o, loc: sorted(o, key=lambda x: x["label"])


def ask(**kw):
    args = dict(pageId=None, widgetId=None, layoutId=None, recordWidgetId=None, keep=None, ext=None,
                index=None, rowId=None, ctx=None, dropId=None, draft=0, formId=None)
    res = R.search_link_options("1", "field_2", None, current={"tenant_id": 1}, **{**args, **kw})
    return json.loads(res.body)


plain = ask()
ok("no keep: the first page, as before", len(plain) == R._PLAIN_MAX_ROWS and plain[0]["id"] == 1, len(plain))
kept = ask(keep="24999")
ok("keep: the row past the page comes back with its name", {"id": 24999, "label": "BK-24999"} in kept, kept[-1])
ok("keep: the answer is no longer than before, and still sorted",
   len(kept) == R._PLAIN_MAX_ROWS and kept[-1]["id"] == 24999, len(kept))
ok("keep in the index answer too", any(o["id"] == 24999 for o in ask(keep="24999", index="1")))
ok("a typed search keeps it as well", any(o["id"] == 24999 for o in ask(keep="24999", q="BK")))

# T2717: a related table the role does not read by itself -- `keep` steps past the filter
# only for what the record really links.
from backend import timer_person  # noqa: E402
timer_person._me = lambda *a: (None, None)
R.link_meta = lambda cur, fid: (5, 9, None, True)
R._require_rows_in_scope = lambda *a: None


class Stored:
    def execute(self, *a): pass
    def fetchall(self): return [(3,)]


R.reachable_tables = lambda c: {1}
ok("closed table: only the linked id is kept", R._kept(Stored(), {}, 1, 2, 5, "7", [3, 4]) == [3])
ok("closed table, no record: nothing is kept", R._kept(Stored(), {}, 1, 2, 5, None, [3, 4]) == [])
R.reachable_tables = lambda c: {1, 5}
ok("a table the role reads: as before", R._kept(Stored(), {}, 1, 2, 5, None, [3, 4]) == [3, 4])
sys.exit(1 if FAIL else 0)
