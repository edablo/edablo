#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2696 -- what a proposal makes the server copy and search is bounded."""
import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from fastapi import HTTPException                               # noqa: E402
from backend import builder_partial as BP, builder_schema as BS, proposal_expand as PE   # noqa: E402

FAIL = 0


def chk(label, cond, detail=""):
    global FAIL
    FAIL += 0 if cond else 1
    print(("PASS  " if cond else "FAIL  ") + label + ("" if cond else "  " + str(detail)))


def status(coro):
    try:
        asyncio.run(coro)
    except HTTPException as e:
        return e.status_code


chk("a proposal past the step limit is refused before any work", status(PE.expand_partial(
    {"ops": [{"kind": "page.section.save", "target": {"pageId": "p"}}] * 201}, {})) == 422)

el = {"id": "w1", "type": "x", "text": "t" * 100}
stored = {"views": [{"id": "v", "sections": [el]}]}
mark = {BP.MARK: BP._hash(el)}
out, missing = BP.restore({"a": [mark]}, stored)
chk("a marker is restored", out == {"a": [el]} and not missing, (out, missing))
out, missing = BP.restore({"a": [mark] * 1000}, stored)
copies = sum(1 for x in out["a"] if x == el)
chk("... but not copied without end", copies <= 1 + BP._SPARE_COPIES and missing, copies)

calls = []
real = BS._ident
BS._ident = lambda x: calls.append(1) or real(x)
items = [{"id": "s%d" % i, "title": "x"} for i in range(1000)]
res = BS.graft_internal("page", {"views": items}, {"views": [dict(x) for x in reversed(items)]})
BS._ident = real
chk("stored items are indexed once, not searched per item", len(calls) < 6000 and res["views"] == items, len(calls))

sys.exit(1 if FAIL else 0)
