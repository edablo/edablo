#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2519: a whole small app in one proposal, applied by the MCP server (mcp/builder.py) on a fake API.
Run from repo root:  python3 backend/scripts/test_mcp_package.py"""
import sys

import os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "mcp"))
import builder as B  # noqa: E402

FAILS = []


def check(name, cond, extra=None):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond or extra is None else f"  -> {extra!r}"))
    if not cond:
        FAILS.append(name)


TOOLS = {"kind": "table.create", "as": "tools", "target": {"table": "new"}, "payload": {"name": "Tools", "fields": ["Tool"]}}
SERIAL = {"kind": "field.create", "target": {"tableId": "$table:tools"}, "payload": {"name": "Serial", "type": "text"}}
ROW = {"kind": "row.create", "as": "laser", "target": {"tableId": "$table:tools"}, "payload": {"Tool": "Laser", "Serial": "A-1"}}
PAGE = {"kind": "page.create", "target": {"pageId": "x_tools"},
        "payload": {"pageId": "x_tools", "views": [{"t": "$tableText:tools", "f": "$field:tools.Serial"}]}}
OPS = [TOOLS, SERIAL, ROW, PAGE]


class Api:
    """edablo: table 501, field 9002, record 7. /resolve puts the ids in as the server does."""
    def __init__(self, fail_at=None, deny_table_delete=False):
        self.calls, self.rows, self.fail_at, self.deny = [], {}, fail_at, deny_table_delete
        self.tables, self.fields = set(), set()

    def _sub(self, v, b):
        if isinstance(v, str):
            if v == "$table:tools" and "tools" in b:
                return b["tools"]
            if v == "$tableText:tools" and "tools" in b:
                return str(b["tools"])
            if v == "$field:tools.Serial" and "tools" in b and 9002 in self.fields:
                return "field_9002"
            return v
        if isinstance(v, list):
            return [self._sub(x, b) for x in v]
        if isinstance(v, dict):
            return {k: self._sub(x, b) for k, x in v.items()}
        return v

    def __call__(self, method, path, body=None, params=None, headers=None):
        self.calls.append((method, path))
        n = sum(1 for m, p in self.calls if m != "GET" and not p.endswith("/resolve"))
        if path.endswith("/resolve"):
            return {"ops": [self._sub(o, body["bindings"]) for o in OPS], "pending": []}
        if method != "GET" and self.fail_at is not None and n == self.fail_at and method == "POST":
            raise RuntimeError("422 nope")
        if (method, path) == ("POST", "/api/raw/tables"):
            self.tables.add(501)
            return {"id": 501, "name": "Tools"}
        if (method, path) == ("POST", "/api/raw/tables/501/fields"):
            self.fields.add(9002)
            return {"id": 9002, "name": "Serial", "type": "text"}
        if (method, path) == ("POST", "/api/baserow/tables/501/rows"):
            self.rows[7] = dict(body)
            return {"Id": 7}
        if (method, path) == ("GET", "/api/baserow/tables/501/data/7"):
            return dict(self.rows[7], Id=7)
        if (method, path) == ("GET", "/api/baserow/tables/501/data"):
            return {"total": len(self.rows)}
        if (method, path) == ("GET", "/api/raw/tables/501/schema"):
            return {"fields": [{"id": 9001}] + [{"id": f} for f in sorted(self.fields)]}
        if (method, path) == ("GET", "/api/comments"):
            return {"items": []}
        if (method, path) == ("POST", "/api/page-config/x_tools"):
            self.page = True
            return {"_rev": 1}
        if (method, path) == ("GET", "/api/page-config/x_tools"):
            return {"_rev": 1} if getattr(self, "page", False) else {"_missing": True}
        if (method, path) == ("DELETE", "/api/sidebar/unlinked-pages/x_tools"):
            self.page = False
            return {}
        if (method, path) == ("DELETE", "/api/baserow/tables/501/rows/7"):
            self.rows.pop(7)
            return {}
        if (method, path) == ("DELETE", "/api/raw/tables/501/fields/9002"):
            if self.deny:
                raise RuntimeError("403 only when undoing")
            self.fields.discard(9002)
            return {}
        if (method, path) == ("DELETE", "/api/raw/tables/501"):
            if self.deny:
                raise RuntimeError("403 only when undoing")
            self.tables.discard(501)
            return {}
        if (method, path) == ("GET", "/api/raw/tables/501/fields/9002/usage"):
            return {"checkable": True, "rows_with_value": len(self.rows)}
        if path.endswith("/dependents"):
            return {"dependents": []}
        raise AssertionError(f"unexpected {method} {path}")


P = {"id": "prp_0123456789ab", "ops": OPS}
check("a package is recognised; a plain proposal is not",
      B.is_package(P) and not B.is_package({"ops": [dict(TOOLS, **{"as": None})]}))
check("row.create in a table the package creates is supported", B.unsupported(P) == [])
check("row.create in an existing table stays panel-only",
      B.unsupported({"ops": [TOOLS, {"kind": "row.create", "target": {"tableId": 938}, "payload": {}}]}) == ["row.create"])
check("row.create naming a table no step creates stays panel-only",
      B.unsupported({"ops": [{"kind": "row.create", "target": {"tableId": "$table:x"}, "payload": {}}]}) == ["row.create"])

api = Api()
res = B.apply_ops(api, P)
posts = [p for m, p in api.calls if m == "POST" and not p.endswith("/resolve")]
check("applied in order with real ids", res["ok"] and posts == [
    "/api/raw/tables", "/api/raw/tables/501/fields", "/api/baserow/tables/501/rows", "/api/page-config/x_tools"], posts)
check("one inverse per step, the record's with its id",
      [i["kind"] for i in res["inverse_ops"]] == ["table.delete_if_seed", "field.delete_if_empty", "row.delete",
                                                  "page.delete_orphan"] and res["inverse_ops"][2]["rowId"] == 7)
check("the server was asked before every step that names an earlier one",
      sum(1 for m, p in api.calls if p.endswith("/resolve")) == 3)

back, left = B.undo_all_or_nothing(api, res["inverse_ops"], {}, proposal_id=P["id"])
check("undo takes the whole back: the example record does not block its own table",
      not left and not api.tables and back == 4, (back, left))

api = Api()
res = B.apply_ops(api, P)
api.rows[7]["Tool"] = "edited by a person"
back, left = B.undo_all_or_nothing(api, res["inverse_ops"], {}, proposal_id=P["id"])
check("an example record somebody edited stops the undo: nothing is deleted",
      back == 0 and left and 501 in api.tables and 7 in api.rows, (back, left))

api = Api(fail_at=4)   # the page write fails
res = B.apply_ops(api, P)
check("a failing step rolls the earlier ones back", not res["ok"] and res["failedAt"] == 3
      and not api.tables and not api.rows and not res["stranded"], res)

api = Api(fail_at=4, deny_table_delete=True)   # what the server does to a token while `applying`
res = B.apply_ops(api, P)
kept = res.get("kept_inverse_ops") or []
check("what the token may not delete while applying is kept for the undo that follows",
      not res["ok"] and [k["kind"] for k in kept] == ["table.delete_if_seed", "field.delete_if_empty"], kept)
api.deny = False
back, left = B.undo_all_or_nothing(api, kept, {}, proposal_id=P["id"])
check("... and that undo leaves nothing behind", not left and not api.tables, (back, left))

print()
if FAILS:
    print(f"{len(FAILS)} FAILED")
    sys.exit(1)
print("OK")
