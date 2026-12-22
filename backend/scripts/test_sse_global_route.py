#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The global SSE stream actually reaches its handler (T1985).

What broke: `GET /api/sse/{page_id}` was declared ABOVE `GET /api/sse/global`.
Starlette matches in declaration order, so `global` became a page id and
`sse_global` never ran. Nothing failed loudly: the shadowing route served a
perfectly healthy stream, just the wrong one.

Pinned here:
  1. the FIRST route matching /api/sse/global is sse_global (order, not presence);
  2. sse_global keeps T1974's presence signal (it used to ride the shadowed route);
  3. a tenant event reaches that tenant's streams only.

No network, no database.

  python3 backend/scripts/test_sse_global_route.py
"""
import asyncio, inspect, os, sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)

PASS, FAIL = 0, []


def check(label, cond, detail=None):
    global PASS
    if cond:
        PASS += 1
        print(f"  ok   {label}")
    else:
        FAIL.append(label)
        print(f"  FAIL {label}" + (f" -- {detail}" if detail else ""))


from backend import router_webhook, sse  # noqa: E402

# 1. route order
first = None
for r in router_webhook.router.routes:
    if getattr(r, "path_regex", None) is not None and r.path_regex.match("/api/sse/global"):
        first = r
        break
check("first route matching /api/sse/global is sse_global",
      first is not None and first.endpoint.__name__ == "sse_global",
      None if first is None else first.endpoint.__name__)

page = next((r for r in router_webhook.router.routes if getattr(r, "path", "") == "/api/sse/{page_id}"), None)
check("the per-page route still exists", page is not None)
check("a real page id still reaches sse_stream",
      page is not None and next(r for r in router_webhook.router.routes
                                if r.path_regex.match("/api/sse/x_abc")).endpoint.__name__ == "sse_stream")

# 2. presence moved with the stream
src = inspect.getsource(router_webhook.sse_global)
check("sse_global touches presence (T1974 kept)", "presence.touch" in src)


# 2b. T2149: the tenant event reaches that tenant's streams only
async def tenant_event():
    a, b = sse.register_global("northwind"), sse.register_global("other")
    pushed = sse.push_tenant_event("northwind", "proposal")
    await asyncio.sleep(0)
    try:
        return pushed, a.qsize(), b.qsize(), (a.get_nowait() if a.qsize() else None)
    finally:
        sse.unregister_global(a)
        sse.unregister_global(b)


pushed, in_a, in_b, ev = asyncio.run(tenant_event())
check("push_tenant_event reaches only that tenant", pushed and in_a == 1 and in_b == 0, (pushed, in_a, in_b))
check("the frame is named and carries no content", ev and ev["type"] == "proposal" and set(ev) == {"type", "ts"}, ev)
check("sse_global registers the stream under its tenant",
      "register_global(tenant_id)" in inspect.getsource(router_webhook.sse_global))
sse._loop = None
check("no loop known yet: False, never raises", sse.push_tenant_event("northwind", "proposal") is False)


print(f"\n{PASS} passed, {len(FAIL)} failed")
sys.exit(1 if FAIL else 0)
