#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2471 -- the AI Builder reads a stored config through the designer's REAL handlers.

T2426 turned get_page_config / get_record_layouts into plain def; router_ai_builder
still awaited them. The TypeError was renamed "id must be a table id for kind page"
on every connector read, and _graft_reads swallowed it, so a page.save would have
been stored without the keys EDABLO keeps for itself. test_builder_partial replaces
_served with a fake, so nothing noticed.

  1. read_config for page (whole, one widget), record_layout, record_form.
  2. A page id where a table id belongs is still a 400; a fault of ours is NOT.
  3. _graft_reads returns the stored keys the contract cuts.
  4. CLASS: no `await f(...)` in backend/ on an imported backend function that is
     plain def. Negative control: the scan sees a planted one.

No database: the tenant and reach checks are stubbed, the files are in a temp dir.
Run: python3 backend/scripts/test_builder_served_reads.py
"""
import ast
import asyncio
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from fastapi import HTTPException                # noqa: E402
from backend import router_ai_builder as R       # noqa: E402
from backend import router_pageconfig as PC      # noqa: E402
from backend import router_recordform as RF      # noqa: E402
from backend import router_recordlayout as RL    # noqa: E402

FAILS = []


def check(name, cond, detail=None):
    print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        FAILS.append(name)
        if detail is not None:
            print("      " + str(detail)[:600])


def outcome(coro):
    """The result, or the exception itself."""
    try:
        return asyncio.run(coro)
    except Exception as e:   # every outcome is judged by the caller
        return e


PAGE = {"_v": 3, "_gridRes": 2, "_rev": 7, "pageId": "pg_t2471", "views": [
    {"id": "v1", "name": "Main", "sections": [
        {"id": "s1", "header": {"visible": True, "title": "S"}, "body": {"kind": "composer", "layout": [
            {"id": "w_one", "type": "text", "x": 0, "y": 0, "w": 4, "h": 4, "config": {"text": "hello"}}]}}]}]}
USER = {"id": 1, "login": "t", "role": "owner", "is_owner": True, "designer": True, "tenant_id": "t2471"}


def stub(tmp):
    """Point the three handlers at files in `tmp`; their own code stays real."""
    for mod in (PC, RL, RF):
        mod._path = lambda i, t=None, n=None, m=mod: os.path.join(tmp, "%s_%s.json" % (m.__name__, i))
        mod.interface_namespace = lambda user, draft: "draft"
    PC._nav_page_blocked = lambda page_id, user: False
    PC._perm_strip_cols = lambda cfg, roles, tenant: cfg
    for mod in (RL, RF):
        mod.require_table_in_tenant = lambda *a: None
        mod.require_table_reachable = lambda *a: None
    R._require = lambda current: None
    with open(PC._path("pg_t2471"), "w", encoding="utf-8") as f:
        json.dump(PAGE, f)


def test_reads():
    r = outcome(R.read_config(kind="page", id="pg_t2471", current=USER))
    check("1 page: the config comes back", isinstance(r, dict) and r["config"]["views"][0]["sections"], repr(r))
    check("1 page: with its revision", isinstance(r, dict) and r["rev"] == 7, repr(r))
    r = outcome(R.read_config(kind="page", id="pg_t2471", widget="w_one", current=USER))
    check("1 page widget: only that widget", isinstance(r, dict) and r["config"].get("id") == "w_one"
          and r["partialOp"] == "page.widget.save", repr(r))
    for kind in ("record_layout", "record_form"):
        r = outcome(R.read_config(kind=kind, id="868", current=USER))
        check("1 %s: the config comes back" % kind, isinstance(r, dict) and isinstance(r["config"], dict), repr(r))


def test_errors():
    for kind in ("record_layout", "record_form"):
        r = outcome(R.read_config(kind=kind, id="pg_t2471", current=USER))
        check("2 %s with a page id: 400" % kind, isinstance(r, HTTPException) and r.status_code == 400, repr(r))
    real = PC.normalize_page_config

    def broken(cfg):
        raise TypeError("a fault of ours")
    PC.normalize_page_config = broken
    try:
        r = outcome(R.read_config(kind="page", id="pg_t2471", current=USER))
        check("2 a fault inside the read is not called a bad id", type(r) is TypeError, repr(r))
        op = {"kind": "page.save", "target": {"pageId": "pg_t2471"}, "payload": {"views": []}}
        r = outcome(R._graft_reads({"ops": [op]}, USER))
        check("2 a fault inside the read does not skip the graft", type(r) is TypeError, repr(r))
    finally:
        PC.normalize_page_config = real


def test_graft():
    sent = outcome(R.read_config(kind="page", id="pg_t2471", current=USER))
    op = {"kind": "page.save", "target": {"pageId": "pg_t2471"},
          "payload": json.loads(json.dumps(sent["config"])) if isinstance(sent, dict) else {}}
    cut = sent.get("removed") if isinstance(sent, dict) else None
    r = outcome(R._graft_reads({"ops": [op]}, USER))
    check("3 the stored config is the BEFORE", isinstance(r, dict) and 0 in r, repr(r))
    check("3 the read cut something, the graft put it back",
          cut and op["payload"].get("_gridRes") == 2, (cut, op["payload"].keys()))
    check("3 the revision is pinned", op["target"].get("baseRev") == 7, op["target"])


def _defs(tree):
    """Top-level function name -> is it async (decorated ones too)."""
    return {n.name: isinstance(n, ast.AsyncFunctionDef) for n in tree.body
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}


def sync_awaits(trees):
    """(module, line, name) of every `await name(...)` where `name` was imported with
    `from .module import name` and is plain def there. A plain def MAY return an
    awaitable; mark such a call with `# sync-await-ok: <why>` -- none exists today."""
    defs = {m: _defs(t) for m, (t, _) in trees.items()}
    hits = []
    for mod, (tree, lines) in trees.items():
        imported = {}
        for n in ast.walk(tree):
            if isinstance(n, ast.ImportFrom) and n.module:
                src = n.module.split(".")[-1]
                for a in n.names:
                    if a.name in defs.get(src, {}):
                        imported[a.asname or a.name] = (src, a.name)
        for n in ast.walk(tree):
            if isinstance(n, ast.Await) and isinstance(n.value, ast.Call) and isinstance(n.value.func, ast.Name):
                hit = imported.get(n.value.func.id)
                if hit and not defs[hit[0]][hit[1]] and "sync-await-ok:" not in lines[n.lineno - 1]:
                    hits.append((mod, n.lineno, n.value.func.id))
    return hits


def test_class():
    trees = {}
    for name in sorted(os.listdir(os.path.join(ROOT, "backend"))):
        if name.endswith(".py"):
            with open(os.path.join(ROOT, "backend", name), encoding="utf-8") as f:
                src = f.read()
            trees[name[:-3]] = (ast.parse(src), src.splitlines())
    hits = sync_awaits(trees)
    check("4 no await on a plain def handler (%d modules)" % len(trees), len(trees) > 50 and not hits, hits)
    a = "def h():\n    return 1\n"
    b = "async def g():\n    from .a import h\n    return await h()\n"
    planted = {"a": (ast.parse(a), a.splitlines()), "b": (ast.parse(b), b.splitlines())}
    check("4 control: the scan sees a planted one", sync_awaits(planted) == [("b", 3, "h")])


with tempfile.TemporaryDirectory() as tmp:
    stub(tmp)
    test_reads()
    test_errors()
    test_graft()
test_class()
print("%s (%d failed)" % ("FAILED" if FAILS else "OK", len(FAILS)))
sys.exit(1 if FAILS else 0)
