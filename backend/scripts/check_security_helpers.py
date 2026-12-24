#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2443 -- the security helpers are used, not written again.

The external audit (parts 1-29) found the same few mistakes in some thirty
routers, each with its own hand-made copy of the protection. Every rule below
names the ONE place that does the job. Old call sites are listed with their
count in security_helpers_baseline.txt; the check fails when a file gets MORE of
them than listed, or when the list is out of date after somebody converted one
(so the list can only shrink).

Rules
  like_pattern    a search pattern built by hand: % and _ typed by a person act
                  as wildcards                 -> filter_patterns.contains / ilike_escape
  field_scope     a route takes a field id and never asks whose field it is
                                               -> tenant_ids.require_field_in_*
  table_gate      workspace + widget + reach asked one by one in a route
                                               -> row_access.require_table_read
  own_window      a list of timestamps counted by hand to limit how often
                                               -> limits.RateLimiter
  own_cache       a module-level dict as a cache: not bounded, and an answer read
                  from a snapshot is served as live -> scoped_cache.ScopedTTLCache
  own_fetch       a request to another server  -> outbound_http.public_get
  own_host        the Host header read by hand -> tenant_context.request_host
  own_tmp         a file written through a hand-made .tmp name: two writers at once
                  publish a mix                -> atomic_json.write_json_atomic
  webhook_secret  the shared secret attached by hand -> outbound_http.secret_headers

Usage: check_security_helpers.py --root . [--update] [--list RULE] [files...]
       exit 1 = a new bypass or a stale list; 2 = nothing was checked
"""
import argparse
import ast
import glob
import io
import os
import re
import sys
import tokenize
from collections import Counter

# rule -> (pattern, files that ARE the helper, what to use)
TEXT_RULES = {
    "like_pattern": (r"""[fF]['"]%\{|['"]%['"]\s*\+""", {"filter_patterns.py"},
                     "filter_patterns.contains(text) / ilike_escape(text)"),
    "own_window": (r"""\bfor\s+(\w+)\s+in\b.*\bif\s+(?:now|time\.\w+\(\))\s*-\s*\1\s*<""", {"limits.py", "attempt_guard.py"},
                   "limits.RateLimiter(name, limit, window).require(key)"),
    "own_cache": (r"""(?i)^_\w*cache\w*(?:\s*:[^=]+)?\s*=\s*(?:\{|dict\(|OrderedDict\()""", {"scoped_cache.py"},
                  "scoped_cache.ScopedTTLCache(name, ttl)"),
    "own_fetch": (r"""\b_?requests\.(?:get|post|put|patch|delete|request|Session)\(|\burlopen\(""", {"outbound_http.py"},
                  "outbound_http.public_get(url) for an address a person typed, baserow_client for Baserow"),
    "own_host": (r"""(?i)b?['"]x-forwarded-host['"]|headers\.get\(\s*b?['"]host['"]""", {"tenant_context.py"},
                 "tenant_context.request_host(request)"),
    "own_tmp": (r"""\.tmp['"]""", {"atomic_json.py"}, "atomic_json.write_json_atomic(path, data)"),
    "webhook_secret": (r"""(?i)['"]x-edablo(?:lo)?-secret['"]""", {"outbound_http.py", "integrations.py"},
                       "outbound_http.secret_headers(url)"),
}

FIELD_BOUNDARY = {"require_field_in_table", "_require_field_in_table", "require_field_in_tenant"}
FIELD_PARAMS = {"field_id", "fieldId"}
BODY_KEYS = {"linkFieldId"}        # read from a body, not from the path
# Routes that ask in their own way. Shape: "file::handler": "why that is enough".
FIELD_EXEMPT = {
    "router_rawdata_fields.py::restore_raw_field":
        "the field is in the trash; its own query asks WHERE id AND table_id",
}
MAX_DEPTH = 4


def code_only(src):
    """The source with comments and stand-alone strings (docstrings) blanked, line
    numbers kept: a rule must not fire on the sentence that explains it."""
    lines = src.splitlines(keepends=True)
    cuts = []
    for tok in tokenize.generate_tokens(io.StringIO(src).readline):
        if tok.type == tokenize.COMMENT:
            cuts.append((tok.start, tok.end))
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            for n in range(node.lineno, node.end_lineno + 1):
                lines[n - 1] = "\n"
    for (row, a), (_r, b) in cuts:
        ln = lines[row - 1]
        if ln != "\n":
            lines[row - 1] = ln[:a] + " " * (b - a) + ln[b:]
    return "".join(lines)


def _calls(fn):
    return {getattr(c.func, "id", getattr(c.func, "attr", "")) for c in ast.walk(fn) if isinstance(c, ast.Call)}


def _route_paths(fn):
    out = []
    for d in fn.decorator_list:
        if isinstance(d, ast.Call) and getattr(d.func, "attr", "") in ("get", "post", "put", "patch", "delete"):
            out.append((d.func.attr, d.args[0].value if d.args and isinstance(d.args[0], ast.Constant) else ""))
    return out


class Tree:
    """Every backend function by name, to follow a route into what it calls. A name
    defined in two modules is followed inside the caller's own module only."""

    def __init__(self, sources):
        self.by_file, self.by_name = {}, {}
        for path, src in sources.items():
            for fn in ast.walk(ast.parse(src)):
                if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    self.by_file.setdefault(path, {})[fn.name] = fn
                    self.by_name.setdefault(fn.name, []).append((path, fn))

    def reaches(self, path, fn, wanted, depth=0, seen=None):
        seen = set() if seen is None else seen
        if (path, fn.name) in seen:
            return False
        seen.add((path, fn.name))
        calls = _calls(fn)
        if calls & wanted:
            return True
        if depth >= MAX_DEPTH:
            return False
        for name in calls:
            own = self.by_file.get(path, {}).get(name)
            places = [(path, own)] if own else self.by_name.get(name, [])
            if len(places) == 1 and self.reaches(places[0][0], places[0][1], wanted, depth + 1, seen):
                return True
        return False


def _body_keys(fn):
    """Constant keys of `x.get("key")` and `x["key"]`."""
    for n in ast.walk(fn):
        k = (n.args[0] if isinstance(n, ast.Call) and getattr(n.func, "attr", "") == "get" and n.args
             else n.slice if isinstance(n, ast.Subscript) else None)
        if isinstance(k, ast.Constant) and isinstance(k.value, str):
            yield k.value


def field_scope(tree, path):
    for fn in tree.by_file.get(path, {}).values():
        names = {a.arg for a in fn.args.args + fn.args.kwonlyargs}
        if not _route_paths(fn) or not (names & FIELD_PARAMS or BODY_KEYS & set(_body_keys(fn))):
            continue
        if "%s::%s" % (os.path.basename(path), fn.name) in FIELD_EXEMPT:
            continue
        # No table in the request: the route looks the table up from the field, and
        # asking about THAT table is the whole question.
        wanted = FIELD_BOUNDARY if "table_id" in names else FIELD_BOUNDARY | {"require_table_in_tenant"}
        if not tree.reaches(path, fn, wanted):
            yield fn.lineno, "%s takes a field id and never asks whose it is" % fn.name


def table_gate(tree, path):
    """The three questions before reading a table, asked by hand: the one that gets
    forgotten is "does any page of theirs lead to this table"."""
    for fn in tree.by_file.get(path, {}).values():
        calls = _calls(fn)
        if "require_table_in_tenant" in calls and any(c.endswith("is_widget_accessible") for c in calls):
            yield fn.lineno, "%s puts the table gate together by hand" % fn.name


TREE_RULES = {"field_scope": (field_scope, "tenant_ids.require_field_in_table / require_field_in_tenant"),
              "table_gate": (table_gate, "row_access.require_table_read(current, table_id, page, widget)")}


def scan(sources):
    """{(rule, file): [(line, text)]}"""
    out, tree = {}, Tree(sources)
    for path, src in sources.items():
        name, code = os.path.basename(path), code_only(src).splitlines()
        for rule, (rx, home, _use) in TEXT_RULES.items():
            if name not in home:
                hits = [(i, ln.strip()[:110]) for i, ln in enumerate(code, 1) for _ in re.findall(rx, ln)]
                if hits:
                    out[(rule, name)] = hits
        if name.startswith("router_"):
            for rule, (fn, _use) in TREE_RULES.items():
                hits = list(fn(tree, path))
                if hits:
                    out[(rule, name)] = hits
    return out


def judge(found, base):
    """[(kind, rule, file, now, listed)]: "new" = a bypass was added, "stale" = the list is too long."""
    out = []
    for key in sorted(set(found) | set(base)):
        now, listed = len(found.get(key, ())), base.get(key, 0)
        if now != listed:
            out.append(("new" if now > listed else "stale", key[0], key[1], now, listed))
    return out


def read_baseline(path):
    base = Counter()
    with open(path, encoding="utf-8") as f:
        for ln in f:
            if ln.strip() and not ln.startswith("#"):
                n, rule, name = ln.split()
                base[(rule, name)] = int(n)
    return base


KNOWN = "# Rules covered: "
HEAD = """# Old call sites that do not use the security helpers yet (T2443).
# Format: <count> <rule> <file in backend/>. Rules: check_security_helpers.py.
# The list only shrinks. Convert a call site, then: check_security_helpers.py --root . --update
"""


def known_rules(path):
    """Rules the list was already written for. --update may list old call sites of
    a NEW rule only: with nothing listed, an old rule means "none left"."""
    with open(path, encoding="utf-8") as f:
        for ln in f:
            if ln.startswith(KNOWN):
                return set(ln[len(KNOWN):].split())
    return set()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--update", action="store_true")
    ap.add_argument("--list", metavar="RULE")
    ap.add_argument("files", nargs="*")      # edablo-lint passes the edited files; the scan is always whole
    a = ap.parse_args()
    backend = os.path.join(a.root, "backend")
    sources = {}
    for p in sorted(glob.glob(os.path.join(backend, "*.py"))):
        with open(p, encoding="utf-8") as f:
            sources[p] = f.read()
    if not sources:
        print("check_security_helpers: nothing checked under %s" % backend)
        return 2
    found = scan(sources)
    use = {r: v[2] for r, v in TEXT_RULES.items()}
    use.update({r: v[1] for r, v in TREE_RULES.items()})
    if a.list:
        for (rule, name), hits in sorted(found.items()):
            if rule == a.list:
                for line, text in hits:
                    print("backend/%s:%d: %s" % (name, line, text))
        return 0
    bpath = os.path.join(backend, "scripts", "security_helpers_baseline.txt")
    base = read_baseline(bpath) if os.path.exists(bpath) else Counter()
    verdicts = judge(found, base)
    if a.update:
        old = known_rules(bpath) if os.path.exists(bpath) else set()
        grown = [v for v in verdicts if v[0] == "new" and v[1] in old]
        if grown:
            print("check_security_helpers: --update never adds a bypass:")
        else:
            with open(bpath, "w", encoding="utf-8") as f:
                f.write(HEAD + KNOWN + " ".join(sorted(use)) + "\n" + "".join("%d %s %s\n" % (len(h), r, n) for (r, n), h in sorted(found.items())))
            print("check_security_helpers: baseline written (%d rows)" % len(found))
            return 0
        verdicts = grown
    for kind, rule, name, now, listed in verdicts:
        if kind == "new":
            print("backend/%s: %s: %d, the list allows %d. Use %s" % (name, rule, now, listed, use[rule]))
            for line, text in found[(rule, name)]:
                print("    line %d: %s" % (line, text))
        else:
            print("backend/%s: %s: %d left, the list says %d. Run check_security_helpers.py --root . --update"
                  % (name, rule, now, listed))
    if verdicts:
        return 1
    print("check_security_helpers: OK (%d files, %d old call sites listed)" % (len(sources), sum(base.values())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
