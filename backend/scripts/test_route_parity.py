#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""test_route_parity.py -- a path the frontend calls must exist in the app (T1504).

WHY. T1348 removed six "callerless" routes by grepping every caller surface, and
missed `/api/widget-aggregate/invalidate` in Table/index.jsx, because the call
sits inside a single ~700-character JSX line. The route went; the call stayed;
the ghost is still there today (T1497). Nothing in the 26 check_* scripts
compares what the frontend CALLS with what FastAPI SERVES -- check_endpoint_calls
guards in-process calls, test_route_prefixes guards where routes are mounted.
So the class "route deleted, call left behind" had no mechanism at all, and the
next tidy-up would have repeated it.

Named test_* on purpose: edablo-build-ok and CI pick those up by glob, so this
needs no change to any runner.

WHAT IS ASSERTED, and in which direction. A frontend path with no matching route
is a FAILURE -- that is the shape that broke, and it is decidable. The reverse
(a route nothing calls) is REPORTED, never failed: this app is called by n8n, by
the chat channel, by curl and by tests, so "no caller in frontend/src" is not
evidence of a dead route. Failing on it would be the exact reasoning error that
deleted a live route in the first place. The count is printed so T1497 has a
list to work from, not a verdict to obey.

MATCHING. Literals are normalised so `${id}` and `{tenant_id}` both become `{}`,
then compared segment by segment against app.routes -- a parameter matches any
single segment, so /api/x/${a}/y answers /api/x/{id}/y. A path that is built at
runtime (a bare variable, a concatenation with no leading literal) is NOT seen
here; that is a known limit, not a silent pass, and it is printed in the summary.
"""
import os
import re
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
SRC = os.path.join(ROOT, "frontend", "src")
BASELINE = os.path.join(os.path.dirname(__file__), "route_parity_baseline.txt")

PASS = 0
FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("  ok  {}".format(name))
    else:
        FAIL += 1
        print("FAIL  {}{}".format(name, ("\n      " + detail) if detail else ""))


from backend.scripts.skip_policy import skip_import  # noqa: E402
try:
    from backend.main import app
except Exception as e:                      # pragma: no cover - env-dependent
    skip_import("test_route_parity", e)

routes = sorted({getattr(r, "path", "") for r in app.routes if getattr(r, "path", "")})

# The same guard test_route_prefixes carries, for the same measured reason: on
# some CI runs the import succeeds but include_router() contributes nothing, and
# the app then holds only the handful of paths main.py declares directly. Judging
# frontend calls against THAT app would report every single one as a ghost --
# a red branch for everybody, about a defect that does not exist.
_ROUTER_MARKERS = ("/api/raw/", "/api/baserow/", "/api/provision/")
if not any(p.startswith(m) for p in routes for m in _ROUTER_MARKERS):
    print("  skip  app came up without any router-mounted route ({} paths) -- "
          "parity cannot be judged".format(len(routes)))
    sys.exit(0)


# T1643: an interpolation at the END of a path that is NOT preceded by "/"
# cannot open a new segment -- it is a query string, or a suffix glued to the
# last one, and neither changes WHICH route answers. `/api/upload-file${qs(ctx)}`
# calls /api/upload-file, and before this the gate reconstructed the literal
# `/api/upload-file{}`, matched it against nothing, and stood red on `dev` while
# the route existed all along (router_files.py).
#
# Narrow on BOTH counts, and the narrowness is the point:
#   * only TRAILING -- `/api/foo${a}/bar` builds a partial SEGMENT, and cutting
#     it to /api/foo would match a DIFFERENT route and pass. That is a false
#     green in the one place nobody would think to look, so it stays unmatched.
#   * only when NOT after "/" -- `/api/foo/${id}` really is a segment and must
#     stay `{}`, or a deleted route with a live caller stops being caught, which
#     is the whole reason this gate exists (T1348).
TRAILING_INTERP = re.compile(r"(?<=[^/])\$\{[^}]*\}$")


def norm(p):
    """/api/x/${id}/y -> /api/x/{}/y ; also FastAPI's {tenant_id} -> {}.

    A TRAILING ${...} not preceded by "/" is dropped -- see TRAILING_INTERP."""
    p = p.split("?")[0].split("#")[0]
    p = TRAILING_INTERP.sub("", p)
    p = re.sub(r"\$\{[^}]*\}", "{}", p)
    p = re.sub(r"\{[^}]*\}", "{}", p)
    if len(p) > 1 and p.endswith("/"):
        p = p[:-1]
    return p


def matches(call, route):
    """A route parameter answers any one segment."""
    a, b = call.strip("/").split("/"), route.strip("/").split("/")
    if len(a) != len(b):
        return False
    return all(y == "{}" or x == y for x, y in zip(a, b))


# /api/ literals are unambiguous: nothing in this frontend routes on /api.
API_LITERAL = re.compile(r"""["'`](/api/[^"'`\s]*)["'`]""")
# /panel/ is BOTH a backend prefix and the SPA's own base, so a bare /panel/x is
# usually a react-router destination. Only take it when it is the first argument
# of something that fetches -- that is the difference between a call and a link.
PANEL_CALL = re.compile(
    r"""\b(?:apiFetch|apiGet|apiPost|apiPut|apiPatch|apiDelete|fetch)\s*\(\s*["'`](/panel/[^"'`\s]*)["'`]"""
)

calls = {}          # a WHOLE path the frontend calls -> [(file, line)]
partials = {}       # a path FRAGMENT that is concatenated with more
files = 0
query_suffixed = 0  # literals whose trailing interpolation was read as a query
for dirpath, _dirs, names in os.walk(SRC):
    for n in names:
        if not n.endswith((".js", ".jsx")):
            continue
        fp = os.path.join(dirpath, n)
        files += 1
        with open(fp, encoding="utf-8") as fh:
            for i, line in enumerate(fh, 1):
                # A path NAMED IN A COMMENT is not a call. Measured the moment
                # T1497 removed the linked-options fallback and left a comment
                # saying what used to be there: this gate reported the comment
                # as the very ghost that had just been deleted. A gate that
                # cannot tell code from prose makes writing the explanation
                # cost you a red build, which is how explanations stop getting
                # written. `://` is excluded so an https:// URL is not read as
                # the start of a comment.
                code = re.split(r"(?<!:)//", line, maxsplit=1)[0]
                for rx in (API_LITERAL, PANEL_CALL):
                    for m in rx.finditer(code):
                        raw = m.group(1)
                        if TRAILING_INTERP.search(raw.split("?")[0].split("#")[0]):
                            query_suffixed += 1
                        path = norm(raw)
                        # A literal that is CONCATENATED with something is only
                        # the front of the real path: `'/api/page-config/' + id`
                        # is a call to /api/page-config/{id}, not to
                        # /api/page-config. Four of the five paths this gate
                        # first reported were exactly that -- false positives
                        # that would have taught the next reader to ignore it.
                        # Two adjacent parameters with no separator (`${f}${qs}`)
                        # are the same thing with a query string glued on.
                        rest = code[m.end():m.end() + 6]
                        # `route.startsWith('/api/pdf/')` asks about a prefix and calls
                        # nothing: a fragment too (red CI twice, T2615 and T2662).
                        prefix = code[:m.start()].rstrip().endswith("startsWith(")
                        partial = prefix or rest.lstrip().startswith("+") or "{}{}" in path
                        bucket = partials if partial else calls
                        bucket.setdefault(path, []).append(
                            (os.path.relpath(fp, ROOT), i))

baseline = set()
if os.path.exists(BASELINE):
    with open(BASELINE, encoding="utf-8") as fh:
        for raw in fh:
            line = raw.split("#")[0].strip()
            if line:
                baseline.add(line)

routes_n = {norm(r) for r in routes}
ghosts = []
for call, where in sorted(calls.items()):
    if call in baseline:
        continue
    if not any(matches(call, r) for r in routes_n):
        ghosts.append((call, where[0]))

# A fragment cannot be matched whole, but it still has to LEAD somewhere: if no
# route begins with it, the thing being built does not exist either. This keeps
# the concatenated call sites checked instead of exempt.
for frag, where in sorted(partials.items()):
    if frag in baseline:
        continue
    head = frag.rstrip("{}")
    if not any(r.startswith(head.rstrip("/")) for r in routes_n):
        ghosts.append((frag + "  (built by concatenation)", where[0]))

# The gate reports its own REACH: a green line that does not say how much it
# looked at cannot be told apart from a green line that looked at nothing.
print("-- {} routes; {} whole paths and {} concatenated fragments called from {} "
      "frontend files; {} trailing interpolation(s) read as a query string; "
      "{} baselined --".format(
          len(routes), len(calls), len(partials), files, query_suffixed,
          len(baseline)))

check("every path the frontend calls exists in the app",
      not ghosts,
      "\n      ".join("{}  ({}:{})".format(c, w[0], w[1]) for c, w in ghosts)
      + ("\n      Either the route was deleted and the call was left behind (T1348's"
         "\n      shape), or the path is built at runtime -- add it to "
         + os.path.basename(BASELINE) + " with a reason." if ghosts else ""))

# The reverse direction: reported, never failed. See the module docstring.
uncalled = [r for r in sorted(routes_n)
            if r.startswith("/api/") and not any(matches(c, r) for c in calls)]
print("  info  {} /api routes have no literal caller in frontend/src "
      "(n8n, chat, curl and tests also call this app -- NOT a verdict)"
      .format(len(uncalled)))

stale = sorted(b for b in baseline
               if b in calls and any(matches(b, r) for r in routes_n))
check("no baselined path has quietly become real",
      not stale,
      "these exist now -- drop them from {}: {}".format(
          os.path.basename(BASELINE), ", ".join(stale)))

print("\n{} passed, {} failed".format(PASS, FAIL))
sys.exit(1 if FAIL else 0)
