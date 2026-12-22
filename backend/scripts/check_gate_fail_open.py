#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A rule loader or an access gate must not answer "allowed" when it broke (T2444, T2464).

In the files that decide access (GATES: gate modules and every router), an
`except` must not hand back the open answer. Caught shapes, by kind:

  answer      returns or assigns True, None, "" or an empty collection; in a
              function named *blocked* / *hidden* / *denied* / refuse_*, False
  default     the open value was set BEFORE the try (or is returned right after
              it) and the handler only passes or logs
  continue    a rule that will not read is skipped
  no-refusal  a refuse_* / require_* / enforce_* function goes on after `except`
  op-table    _require_widget_op(...) without table_id=
  op-direct   widget_op_allowed(...) called directly, so nothing ties the widget
              to the table (R2-03, R2-11, R2-35)

The handler calls refuse_unreadable(), raises, or returns a refusal. Where the
value IS the refusal (an empty set of readable tables), say so on the line or in
the comment right above it:

    # deny-ok: <why this value refuses>

Where nothing is decided (a label, a statistic), the place is listed in
gate_fail_open_baseline.txt with a count and a reason, written by hand: there is
no --update. More hits than listed fail, fewer fail too, so the list follows the code.

Usage: check_gate_fail_open.py --root .        exit 1 = a violation, 2 = nothing checked
"""
import argparse
import ast
import glob
import os
import re
import sys

# Files whose functions answer "may this caller ...". A new one belongs here.
GATES = ("permissions*.py", "recordlayout_perms.py", "table_access.py", "table_reach.py",
         "row_scope*.py", "widget_scope.py", "widget_boundary.py", "widget_context.py",
         "card_scope.py", "link_scope.py", "link_dim_filter.py", "filter_field_gate.py",
         "stat_filter_gate.py", "validate.py", "baserow_rows_common.py", "recordform_gates.py",
         "ai_gate.py", "ai_data_write.py", "row_access.py", "tenant_ids.py", "limits.py",
         "body_limit.py", "session_liveness.py", "tenant_context.py", "twofa_policy.py", "tenant_auth.py",
         # T2464 (R2-38): who is calling, what a token may do, where a request may go,
         # what a form / section / link shows -- and every route.
         "deps.py", "twofa.py", "personal_tokens.py", "user_tokens.py", "machine_auth.py",
         "invite_tokens.py", "file_tokens.py", "baserow_token_perms.py", "*_guard.py", "sse_row_scope.py",
         "platform_tables.py", "op_reach.py", "tenant_users.py", "tenant_settings.py", "privileged.py",
         "public_demo.py", "public_link_author.py", "public_form_defaults.py", "form_visibility.py",
         "section_rules.py", "unlinked_pages.py", "main.py", "router_*.py")
ROOT_GATES = ("auth.py",)                    # next to backend/, not in it
BASELINE = "gate_fail_open_baseline.txt"
MARK = re.compile(r"#\s*deny-ok:\s*\S")
_EMPTY_CALLS = {"set", "dict", "list", "tuple", "frozenset"}


def _permissive(node):
    if node is None:
        return True
    if isinstance(node, ast.Constant):
        return node.value is True or node.value is None or node.value == ""
    if isinstance(node, (ast.List, ast.Set)):
        return not node.elts
    if isinstance(node, ast.Tuple):
        return all(_permissive(e) for e in node.elts)
    if isinstance(node, ast.Dict):
        return not node.keys
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        if node.func.id in _EMPTY_CALLS:
            return not node.args and not node.keywords
        if node.func.id == "swallowed":
            return len(node.args) > 1 and _permissive(node.args[1])
    return False


def _in_handler(stmts):
    """Statements of a handler, not those of a function defined inside it."""
    for st in stmts:
        if isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        yield st
        for field in ("body", "orelse", "finalbody"):
            yield from _in_handler(getattr(st, field, []) or [])


_PARSE = {"ValueError", "TypeError", "IndexError"}
_PARSE_CALLS = {"int", "float", "str", "replace", "split", "get", "strip"}


def _harmless(try_node, handler):
    """Two handlers that are not "the rules would not read": the file is ABSENT
    (nothing configured), and one value that is not a number. `True` is never
    harmless: it is judged on its own."""
    t = handler.type
    names = {getattr(e, "id", getattr(e, "attr", "?")) for e in (t.elts if isinstance(t, ast.Tuple) else [t])} if t else set()
    if names == {"FileNotFoundError"}:
        return True
    calls = {getattr(c.func, "id", getattr(c.func, "attr", "?"))
             for st in try_node.body for c in ast.walk(st) if isinstance(c, ast.Call)}
    return bool(names) and names <= _PARSE and calls <= _PARSE_CALLS


def _is_bool(node):
    return isinstance(node, ast.Constant) and isinstance(node.value, bool)


def _marked(lines, lineno):
    if MARK.search(lines[lineno - 1]):
        return True
    i = lineno - 2
    while i >= 0 and lines[i].lstrip().startswith("#"):
        if MARK.search(lines[i]):
            return True
        i -= 1
    return False


NEGATIVE = re.compile(r"blocked|hidden|denied|refuse|forbidden|locked")
MUST_RAISE = re.compile(r"^_*(?:refuse|require|reject|enforce|assert|guard)_")
OP_HOME = {"permissions.py", "baserow_rows_common.py"}    # where the helper and _require_widget_op live


def _body_of(fn):
    """Every node of a function, not those of a function defined inside it."""
    todo = list(ast.iter_child_nodes(fn))
    while todo:
        n = todo.pop()
        yield n
        if not isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            todo.extend(ast.iter_child_nodes(n))


def _blocks(node):
    for field in ("body", "orelse", "finalbody"):
        stmts = getattr(node, field, None)
        if isinstance(stmts, list):
            yield stmts


def _names(target):
    return {n.id for n in ast.walk(target) if isinstance(n, ast.Name)}


def _assigned(st):
    """{name: value} a statement writes."""
    if isinstance(st, ast.Assign):
        if len(st.targets) == 1 and isinstance(st.targets[0], ast.Tuple) and isinstance(st.value, ast.Tuple) \
                and len(st.targets[0].elts) == len(st.value.elts):
            return {n: v for t, v in zip(st.targets[0].elts, st.value.elts) for n in _names(t)}
        return {n: st.value for t in st.targets for n in _names(t)}
    if isinstance(st, ast.AnnAssign) and st.value is not None:
        return {n: st.value for n in _names(st.target)}
    return {}


def _falls_through(stmts):
    """The handler ends and the function goes on (it only logged, or did nothing)."""
    return not any(isinstance(st, (ast.Return, ast.Raise, ast.Continue, ast.Break, ast.Assign, ast.AugAssign, ast.AnnAssign))
                   or (isinstance(st, ast.Expr) and isinstance(st.value, ast.Call)
                       and MUST_RAISE.match(getattr(st.value.func, "id", getattr(st.value.func, "attr", "")) or ""))
                   for st in _in_handler(stmts))


def _function_hits(fn):
    """(line, kind, node) for each handler of one function that answers "allowed"."""
    negative = bool(NEGATIVE.search(fn.name))

    def open_(v):
        if negative and isinstance(v, ast.Constant) and isinstance(v.value, bool):
            return v.value is False                  # is_hidden(): False is the open answer
        return _permissive(v)

    nodes = [fn] + list(_body_of(fn))
    after = {id(st): stmts[i + 1] for n in nodes for stmts in _blocks(n)
             for i, st in enumerate(stmts[:-1])}
    for node in nodes:
        if not isinstance(node, (ast.Try, getattr(ast, "TryStar", ast.Try))):
            continue
        written = {n for st in node.body for x in ast.walk(st) for n in _assigned(x)}
        # what each name holds when the try starts: the LAST write above it
        before = {}
        for x in sorted((n for n in nodes if isinstance(n, (ast.Assign, ast.AnnAssign)) and n.lineno < node.lineno),
                        key=lambda n: n.lineno):
            before.update(_assigned(x))
        for h in node.handlers:
            mild = _harmless(node, h)
            for st in _in_handler(h.body):
                if isinstance(st, (ast.Return, ast.Assign)) and open_(st.value) and not (mild and not _is_bool(st.value)):
                    yield st.lineno, "answer"
                if isinstance(st, ast.Continue) and not mild:
                    yield st.lineno, "continue"
            if mild or not _falls_through(h.body):
                continue
            nxt = after.get(id(node))
            if MUST_RAISE.match(fn.name):
                yield h.lineno, "no-refusal"
            elif any(n in before and open_(before[n]) for n in written):
                yield h.lineno, "default"
            elif isinstance(nxt, ast.Return) and open_(nxt.value):
                yield h.lineno, "default"


KINDS = {
    "answer": "permissive answer inside except",
    "continue": "a rule that will not read is skipped (`continue` inside except)",
    "default": "except lets a permissive default stand",
    "no-refusal": "a function that must refuse goes on after except",
    "op-direct": "direct widget_op_allowed(...): use _require_widget_op(..., table_id=)",
    "op-table": "_require_widget_op without table_id=",
}


def _op_names(tree):
    """Every name the module gives widget_op_allowed."""
    return {"widget_op_allowed"} | {a.asname for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)
                                   for a in n.names if a.name == "widget_op_allowed" and a.asname}


def hits(src, name, gate=True):
    """[(line, kind, function)], `# deny-ok:` lines left out."""
    lines, tree, out = src.splitlines(), ast.parse(src, name), set()
    ops = _op_names(tree) if os.path.basename(name) not in OP_HOME else set()
    fns = [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    tree.name = "<module>"
    for fn in fns + [tree]:
        if gate:
            out.update((ln, kind, fn.name) for ln, kind in _function_hits(fn))
        for c in _body_of(fn):
            if isinstance(c, ast.Call):
                called = getattr(c.func, "id", getattr(c.func, "attr", ""))
                if called == "_require_widget_op" and not any(k.arg in ("table_id", None) for k in c.keywords):
                    out.add((c.lineno, "op-table", fn.name))
                elif called in ops:
                    out.add((c.lineno, "op-direct", fn.name))
    return sorted(h for h in out if not _marked(lines, h[0]))


def scan(src, name, gate=True):
    lines = src.splitlines()
    return [(ln, "%s: %s" % (KINDS[k], lines[ln - 1].strip())) for ln, k, _fn in hits(src, name, gate)]


def read_baseline(path):
    """({(kind, file, function): count}, [problem]). Each line carries its reason."""
    base, wrong = {}, []
    with open(path, encoding="utf-8") as f:
        for i, ln in enumerate(f, 1):
            if not ln.strip() or ln.startswith("#"):
                continue
            m = re.match(r"(\d+) (\S+) ([^\s:]+)::(\S+)\s+# (\S.*)$", ln.rstrip())
            if not m or m.group(2) not in KINDS or len(m.group(5).split()) < 3:
                wrong.append("%s:%d: want `<count> <kind> <file>::<function>  # <why this is not a fail-open>`" % (BASELINE, i))
            elif (m.group(2), m.group(3), m.group(4)) in base:
                wrong.append("%s:%d: listed twice" % (BASELINE, i))
            else:
                base[(m.group(2), m.group(3), m.group(4))] = int(m.group(1))
    return base, wrong


def check(root):
    """([problem], gate files, scanned files, listed places)"""
    backend = os.path.join(root, "backend")
    by_pattern = {pat: glob.glob(os.path.join(backend, pat)) for pat in GATES}
    by_pattern.update({n: glob.glob(os.path.join(root, n)) for n in ROOT_GATES})
    gates = {p for ps in by_pattern.values() for p in ps}
    files = sorted(set(glob.glob(os.path.join(backend, "*.py"))) | gates)
    if not gates:
        return None
    # a renamed gate file would drop out of the scan without a word
    out = ["GATES names %s and no such file exists: follow the rename" % pat
           for pat, ps in sorted(by_pattern.items()) if not ps]
    bpath = os.path.join(backend, "scripts", BASELINE)
    base, wrong = read_baseline(bpath) if os.path.exists(bpath) else ({}, [])
    out += wrong
    found = {}
    for p in files:
        with open(p, encoding="utf-8") as f:
            src = f.read()
        lines = src.splitlines()
        for ln, kind, fn in hits(src, p, p in gates):
            found.setdefault((kind, os.path.basename(p), fn), []).append(
                "%s:%d: %s: %s" % (os.path.relpath(p, root), ln, KINDS[kind], lines[ln - 1].strip()))
    for key in sorted(set(found) | set(base)):
        now, listed = found.get(key, []), base.get(key, 0)
        if len(now) > listed:
            out += now + ["    %d here, %d listed" % (len(now), listed)]
        elif len(now) < listed:
            out.append("%s: %s %s::%s lists %d, the code has %d: correct the line" % ((BASELINE,) + key + (listed, len(now))))
    return out, len(gates), len(files), sum(base.values())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("files", nargs="*")          # edablo-lint passes the edited files; the scan is always whole
    root = ap.parse_args().root
    got = check(root)
    if got is None:
        print("check_gate_fail_open: nothing checked under %s" % root)
        return 2
    out, gates, files, listed = got
    if out:
        print("\n".join(out))
        print("check_gate_fail_open: FAILED. refuse_unreadable() or a refusal; `# deny-ok: <why>` when the value itself "
              "refuses; a line with a reason in backend/scripts/%s when nothing is decided there." % BASELINE)
        return 1
    print("check_gate_fail_open: OK (%d gate files, %d files for widget ops, %d places listed with a reason)"
          % (gates, files, listed))
    return 0


if __name__ == "__main__":
    sys.exit(main())
