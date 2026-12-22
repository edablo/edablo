#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2369: the manual's chapter about Claude connectors lists exactly the tools the
connector registers.

The connector lives in a private repository (infra/edablo-mcp there), so the
list is kept here as connector_tools_snapshot.json and compared twice:
  chapter  == snapshot   everywhere, CI included
  snapshot == server.py  where the checkout is (EDABLO_CONNECTORS_DIR, default
                         a clone in the home directory); read with `ast`, never imported
Refresh after the connector changes: python3 backend/scripts/test_manual_connector_tools.py --write

T2379: the MCP server of the self-hosted package (mcp/server.py) is in THIS repository,
so its chapter (connect-your-ai.md) is compared with the code directly, everywhere.
"""
import ast
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
CHAPTER = os.path.join(ROOT, "docs", "manual", "en", "claude-connectors.md")
SNAPSHOT = os.path.join(HERE, "connector_tools_snapshot.json")
SERVER = os.path.join(os.environ.get("EDABLO_CONNECTORS_DIR", "/srv/the connector repository"),
                      "infra", "edablo-mcp", "server.py")


OWN_CHAPTER = os.path.join(ROOT, "docs", "manual", "en", "connect-your-ai.md")
OWN_SERVER = os.path.join(ROOT, "mcp", "server.py")


def registered(src):
    """{"data": [...], "designer": [...]}: functions decorated with @_tool(...) and the
    ones registered by a call, `name = _tool(RO)(name)`."""
    out = {"data": set(), "designer": set()}

    def is_tool(call):
        return isinstance(call, ast.Call) and getattr(call.func, "id", "") == "_tool"

    for top in ast.parse(src).body:
        scope = "designer" if isinstance(top, ast.If) and "'designer'" in ast.unparse(top.test) else "data"
        for node in ast.walk(top):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and any(map(is_tool, node.decorator_list)):
                out[scope].add(node.name)
            elif isinstance(node, ast.Call) and is_tool(node.func) and node.args and isinstance(node.args[0], ast.Name):
                out[scope].add(node.args[0].id)
    out["data"].discard("fn")
    return {k: sorted(v) for k, v in out.items()}


def described(md):
    """The first cell of every table row in the two "Tools of the ... connector" sections."""
    out = {}
    for kind in ("data", "designer"):
        part = re.search(r"^## Tools of the %s connector$(.*?)(?=^## |\Z)" % kind, md, re.S | re.M)
        out[kind] = sorted(re.findall(r"^\| `(\w+)` \| \S.{15,} \|$", part.group(1), re.M)) if part else []
    return out


def diff(a, b):
    return [f"{k}: {n}" for k in ("data", "designer") for n in sorted(set(a[k]) ^ set(b[k]))]


def main():
    here = os.path.isfile(SERVER)
    code = registered(open(SERVER, encoding="utf-8").read()) if here else None
    if "--write" in sys.argv:
        if not here:
            print("FAIL no connector checkout at", SERVER)
            return 1
        with open(SNAPSHOT, "w", encoding="utf-8") as fh:
            json.dump(code, fh, indent=1)
            fh.write("\n")
    snap = json.load(open(SNAPSHOT, encoding="utf-8"))
    md = open(CHAPTER, encoding="utf-8").read()
    man = described(md)
    total = sum(map(len, snap.values()))
    fails = 0

    def check(name, ok, detail=""):
        nonlocal fails
        fails += not ok
        print(("PASS " if ok else "FAIL ") + name + ("" if ok else "  -> " + detail))

    check(f"the chapter lists the {total} tools of the connector, no more and no fewer",
          total > 10 and man == snap, "; ".join(diff(man, snap)))
    if here:
        check("the snapshot is what server.py registers", code == snap,
              "; ".join(diff(code, snap)) + " (refresh with --write)")
    else:
        print("SKIP server.py: no connector checkout here, the snapshot stands in")
    own_code = registered(open(OWN_SERVER, encoding="utf-8").read())
    own_md = open(OWN_CHAPTER, encoding="utf-8").read()
    own_total = sum(map(len, own_code.values()))
    check(f"connect-your-ai.md lists the {own_total} tools of mcp/server.py, no more and no fewer",
          own_total > 10 and len(own_code["designer"]) == 5 and described(own_md) == own_code,
          "; ".join(diff(described(own_md), own_code)))
    own_gone = described(re.sub(r"^\| `edablo_undo` .*\n", "", own_md, flags=re.M))
    check("control: a tool removed from connect-your-ai.md is noticed",
          diff(own_gone, own_code) == ["designer: edablo_undo"])
    gone = described(re.sub(r"^\| `edablo_link` .*\n", "", md, flags=re.M))
    check("control: a tool removed from the chapter is noticed", diff(gone, snap) == ["data: edablo_link"])
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
