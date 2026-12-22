#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Gate: a fallback may be broad, but it may not be SILENT -- and there must
never be more silent ones than there were yesterday.

What it flags: an `except Exception` / `except:` / `except (..., Exception)`
handler whose body is made up ENTIRELY of neutral statements (pass, continue,
return None/0/''/False/[]/{}/set()) and which neither logs nor re-raises. Such a
handler turns a crash into an answer the caller cannot tell apart from a real
one -- see T944 (28 pins indexed instead of 36) and T985 (multi-source tiles
rendering 0.0 because the filter engine raised NameError).

Why a BASELINE and not a clean-desk rule: the backend has ~200 of these and
most are deliberate and correct (`twofa.enabled_row_ids` feeds a badge and says
so; `tenant_context.filter_table_ids_in_tenant` fails closed on purpose).
Sweeping them all would break things designed to work that way. So this is a
ratchet: today's set is frozen in silent_except_baseline.txt, and the gate fails
only when a NEW one appears. The baseline is a debt list meant to shrink.

Baseline keys are `file::function::payload`, deliberately NOT line numbers --
line numbers churn on every edit above them and would make the file useless.

Two ways off the list:
  1. Make it loud    -- call swallow() from backend/observability/swallow.py.
  2. Declare it      -- `# silent-ok: <reason>` on the `except` line or the one
                        above. Reviewed and intentional; excluded from the scan.

Usage (from the repo root):
  python3 backend/scripts/check_silent_except.py            # gate; exit 1 on new
  python3 backend/scripts/check_silent_except.py --report   # full current list
  python3 backend/scripts/check_silent_except.py --update   # rewrite baseline
  python3 backend/scripts/check_silent_except.py --root R f1 f2 ...   # lint mode

T1125 S4 -- LINT MODE, and why it exists. Named files narrow what BLOCKS: a new
silent fallback in a file the caller touched exits 1, one anywhere else is
printed as context and returns 0. Without that split this gate could not join
edablo-lint at all, because it reads the whole backend: one session's debt would
turn every parallel session red, and the standing rule for tree-red-that-is-not-
mine is to report it rather than fix it (KL-285) -- so everyone would simply be
stuck. Same courtesy check_import_cycles and check_test_imports extend. With no
files named, every hit blocks, which is the manual/CI behaviour and unchanged.
"""

import ast
import os
import sys
import gate_root   # T1561: say WHICH tree was scanned
from collections import Counter

HERE = os.path.dirname(os.path.realpath(__file__))     # T967: realpath, not abspath
BACKEND = os.path.dirname(HERE)
BASELINE = os.path.join(HERE, "silent_except_baseline.txt")
# T1511: the second class gets its OWN ratchet. Mixing it into the first would
# move the total without anyone being able to see which kind moved -- and the
# whole complaint about the first ratchet was that its number said nothing
# about the risk behind it.
SUB_BASELINE = os.path.join(HERE, "silent_except_substitute_baseline.txt")
SKIP_DIRS = {"__pycache__", "node_modules", ".git", "venv", ".venv"}
MARKER = "silent-ok:"

# A handler is "loud" if anything in it logs, reports or re-raises.
LOUD = ("log", "print", "capture", "sentry", "warn", "error", "exception",
        "traceback", "swallow")


def _neutral(node):
    """Return a short label if the statement produces a neutral value, else None."""
    if isinstance(node, ast.Pass):
        return "pass"
    if isinstance(node, ast.Continue):
        return "continue"
    if isinstance(node, ast.Return):
        v = node.value
        if v is None:
            return "return"
        if isinstance(v, ast.Constant):
            if v.value is None:
                return "return None"
            if v.value is False:
                return "return False"
            if v.value == 0:
                return "return %r" % (v.value,)
            if v.value == "":
                return "return ''"
        if isinstance(v, ast.List) and not v.elts:
            return "return []"
        if isinstance(v, ast.Dict) and not v.keys:
            return "return {}"
        if isinstance(v, ast.Call):
            nm = getattr(v.func, "id", None) or getattr(v.func, "attr", None)
            if nm in ("set", "list", "dict") and not v.args:
                return "return %s()" % nm
    return None


def _cleanup_then_neutral(body):
    """T1511: the shape the first class cannot see -- a handler that TIDIES UP and
    then substitutes.

        except Exception:
            try: cur.execute('ROLLBACK TO SAVEPOINT ...')
            except Exception: pass
            return {}

    Every statement is not neutral (the rollback is real work), so `all(kinds)`
    is False and the handler never reaches the baseline -- while it hands back a
    well-formed `{}` that no caller can tell from success. Measured 2026-09-06:
    `permissions_linkfilter._source_row_values` returns `{}` for the SOURCE
    RECORD of a link filter, so the filter is computed on nothing.

    Recognised NARROWLY: the preceding statements must each be a nested try/except
    -- cleanup that guards itself because it may fail too -- followed by ONE
    neutral statement. A bare call was in the first draft and produced a false
    positive on the spot: `findings.append(...); continue` in check_pageconfig_ids
    RECORDS the problem and moves on, which is the opposite of swallowing it. A
    gate whose first result has to be sifted teaches the reader to ignore it, so
    the rule is narrow on purpose: `conn.close(); return None` is not caught here,
    and that is a known, accepted gap rather than a silent one.
    """
    if len(body) < 2:
        return None
    last = _neutral(body[-1])
    if not last:
        return None
    if not all(isinstance(st, ast.Try) for st in body[:-1]):
        return None
    return "cleanup; " + last


def _loud(handler):
    for n in ast.walk(handler):
        if isinstance(n, ast.Raise):
            return True
        if isinstance(n, ast.Call):
            if any(k in ast.dump(n.func).lower() for k in LOUD):
                return True
    return False


def _broad(handler):
    t = handler.type
    if t is None:
        return True
    if isinstance(t, ast.Name) and t.id in ("Exception", "BaseException"):
        return True
    if isinstance(t, ast.Tuple):
        ids = [getattr(e, "id", "") for e in t.elts]
        return "Exception" in ids or "BaseException" in ids
    return False


def _declared(lines, lineno):
    """`# silent-ok:` on the except line or the line directly above it."""
    for i in (lineno - 1, lineno - 2):
        if 0 <= i < len(lines) and MARKER in lines[i]:
            return True
    return False


def _misplaced_marker(lines, lineno, span=8):
    """Distance to a `silent-ok:` marker that is present but TOO FAR ABOVE.

    The rule (marker on the `except` line or exactly one above) is documented in
    KL-436, and it still caught two sessions in one day -- both had written the
    marker, both had put a multi-line justification between it and the `except`.
    A gate that answers "you did not declare it" when the truth is "you declared
    it three lines up" sends the reader to re-read the rule instead of to the
    line they have to move. So: find it and say where it is.
    """
    for back in range(3, span + 1):
        i = lineno - back
        if 0 <= i < len(lines) and MARKER in lines[i]:
            return back
    return None


class _Scan(ast.NodeVisitor):
    def __init__(self, rel, lines):
        self.rel, self.lines, self.stack, self.hits = rel, lines, [], []
        self.subs = []   # T1511: cleanup-then-substitute, counted separately

    def visit_FunctionDef(self, node):
        self.stack.append(node.name)
        self.generic_visit(node)
        self.stack.pop()

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_ExceptHandler(self, node):
        if _broad(node) and not _loud(node) and not _declared(self.lines, node.lineno):
            kinds = [_neutral(s) for s in node.body]
            where = ".".join(self.stack) or "<module>"
            if kinds and all(kinds):
                self.hits.append(("%s::%s::%s" % (self.rel, where, "; ".join(kinds)),
                                  node.lineno))
            else:
                sub = _cleanup_then_neutral(node.body)
                if sub:
                    self.subs.append(("%s::%s::%s" % (self.rel, where, sub), node.lineno))
        self.generic_visit(node)


def scan(which="hits"):
    """which='hits' -- the neutral-body class (the original ratchet);
       which='subs' -- T1511's cleanup-then-substitute class, its own baseline."""
    hits = []
    for dirpath, dirnames, filenames in os.walk(BACKEND):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for fn in sorted(filenames):
            if not fn.endswith(".py"):
                continue
            path = os.path.join(dirpath, fn)
            try:
                src = open(path, encoding="utf-8").read()
                tree = ast.parse(src)
            except Exception as e:
                print("WARN: cannot parse %s (%s)" % (path, e), file=sys.stderr)
                continue
            s = _Scan(os.path.relpath(path, BACKEND), src.splitlines())
            s.visit(tree)
            hits.extend(s.hits if which == "hits" else s.subs)
    return sorted(hits)


def read_sub_baseline():
    if not os.path.exists(SUB_BASELINE):
        return Counter()
    out = Counter()
    with open(SUB_BASELINE, encoding="utf-8") as fh:
        for raw in fh:
            line = raw.split("#")[0].strip()
            if line:
                out[line] += 1
    return out


def read_baseline():
    if not os.path.exists(BASELINE):
        return Counter()
    with open(BASELINE, encoding="utf-8") as f:
        return Counter(l.strip() for l in f
                       if l.strip() and not l.startswith("#"))


def write_baseline(hits):
    with open(BASELINE, "w", encoding="utf-8") as f:
        f.write("# Generated by check_silent_except.py --update (T990).\n")
        f.write("# Silent broad-except fallbacks known at freeze time. This list is\n")
        f.write("# DEBT: it may shrink, never grow. New entries fail the gate.\n")
        f.write("# Off the list: call swallow(), or annotate `# silent-ok: <reason>`.\n")
        for key, _ in hits:
            f.write(key + "\n")


def main():
    argv = sys.argv[1:]
    args = set(a for a in argv if a.startswith("--"))
    # T1125 S4: --root retargets the scan (edablo-lint resolves it from the first
    # file arg, so a session WORKTREE is scanned rather than the main tree the
    # symlinked script lives in -- the T126 lesson). --narrow says the named files
    # define what BLOCKS; without it every hit blocks, which is the manual/CI
    # behaviour. --narrow with an empty list therefore blocks nothing, which is
    # correct: the caller changed no backend file.
    global BACKEND, BASELINE
    narrow = "--narrow" in args
    named, i = [], 0
    while i < len(argv):
        a = argv[i]
        if a == "--root" and i + 1 < len(argv):
            root = argv[i + 1]
            BACKEND = os.path.join(root, "backend")
            BASELINE = os.path.join(BACKEND, "scripts", "silent_except_baseline.txt")
            i += 2
            continue
        if not a.startswith("--"):
            named.append(os.path.realpath(a))
        i += 1
    named = set(named)

    # T1669: the whole domain of this gate is *.py under BACKEND. With no such files
    # `scan()` returns nothing and the tail prints "OK (0 silent fallbacks, all
    # baselined)" -- a green verdict about a tree that was never walked. The 0 is a clue
    # a careful reader could catch, but "OK" is still the word, and a caller who passed a
    # wrong --root gets told the backend is clean.
    _py = 0
    if os.path.isdir(BACKEND):
        for _dp, _dn, _fn in os.walk(BACKEND):
            _py += sum(1 for f in _fn if f.endswith(".py"))
            if _py:
                break
    if not _py:
        return gate_root.nothing_to_check(
            "check_silent_except", BACKEND, "no .py file",
            "Pass --root <repo>. A clean bill of health for an unwalked tree is",
            "the failure this gate exists to prevent, applied to itself.")

    hits = scan()
    subs = scan("subs")

    if "--report" in args:
        print("-- cleanup-then-substitute (T1511) --")
        for key, line in subs:
            print("%s  (line %d)" % (key, line))
        print("-- neutral body --")
        for key, line in hits:
            print("%s  (line %d)" % (key, line))
        print("TOTAL %d" % len(hits))
        return 0

    if "--update" in args:
        write_baseline(hits)
        with open(SUB_BASELINE, "w", encoding="utf-8") as fh:
            fh.write("# silent_except_substitute_baseline.txt -- T1511.\n"
                     "# A broad except that TIDIES UP and then substitutes a neutral\n"
                     "# value. The first ratchet cannot see it: the body is not all\n"
                     "# neutral (the cleanup is real work), yet the caller still gets a\n"
                     "# well-formed answer it cannot tell from success.\n"
                     "# May only SHRINK. Fix with swallowed() from observability.swallow.\n")
            for key, _ in sorted(subs):
                fh.write(key + "\n")
        print("baseline updated: %d entries, %d substitute(s)" % (len(hits), len(subs)))
        return 0

    base = read_baseline()
    now = Counter(k for k, _ in hits)
    lines_by_key = {}
    for k, ln in hits:
        lines_by_key.setdefault(k, []).append(ln)

    added = []
    for key, count in sorted(now.items()):
        extra = count - base.get(key, 0)
        if extra > 0:
            for ln in lines_by_key[key][-extra:]:
                added.append((key, ln))

    def _is_mine(key):
        if not narrow:
            return True
        rel = key.split("::", 1)[0]
        return os.path.realpath(os.path.join(BACKEND, rel)) in named

    mine = [(k, ln) for k, ln in added if _is_mine(k)]
    theirs = [(k, ln) for k, ln in added if not _is_mine(k)]

    for key, ln in theirs:
        f, func, payload = key.split("::", 2)
        print("  (elsewhere in the tree) %s:%d  %s  ->  %s" % (f, ln, func, payload))

    # T1511: BOTH classes are reported before anything returns. In the first
    # draft this block sat after the first-class `return 1`, so a handler that
    # tripped both ratchets was announced only as the inner `pass` -- the reader
    # fixes that one and the substitution underneath stays. A gate that reports
    # one of two live faults teaches you to trust the count it prints.
    sub_base = read_sub_baseline()
    sub_now = Counter(k for k, _ in subs)
    sub_added = [(k, ln) for k, ln in subs if sub_now[k] > sub_base.get(k, 0)]
    if sub_added:
        print("SILENT-EXCEPT GATE: %d new cleanup-then-substitute handler(s)" % len(sub_added))
        print("The body is not all-neutral, so the other ratchet does not see it --")
        print("but the caller still receives a well-formed value it cannot tell from")
        print("success. Fix with swallowed(where, value, **ctx).")
        for key, ln in sub_added:
            f, func, payload = key.split("::", 2)
            print("  %s:%d  %s  ->  %s" % (f, ln, func, payload))
    else:
        sub_gone = sum(sub_base.values()) - sum(sub_now.values())
        if sub_gone > 0:
            print("  substitutes: %d (%d fewer than baseline -- run --update to lock it in)"
                  % (sum(sub_now.values()), sub_gone))
        else:
            print("  substitutes: %d, all baselined" % sum(sub_now.values()))

    if mine:
        print("SILENT-EXCEPT GATE: %d new silent fallback(s)" % len(mine))
        print("A broad except whose body only returns a neutral value hides the error")
        print("and hands the caller a fake answer. Fix by calling swallow(), or")
        print("annotate `# silent-ok: <reason>` if the silence is genuinely intended.")
        print("The marker only counts on the `except` line or the one DIRECTLY above.")
        for key, ln in mine:
            f, func, payload = key.split("::", 2)
            note = ""
            try:
                with open(os.path.join(BACKEND, f), encoding="utf-8") as fh:
                    src = fh.read().splitlines()
            # silent-ok: this is the REPORT path -- a file we cannot re-read just
            # gets the plain message, and failing here would hide the finding
            except OSError:
                src = None
            if src is not None:
                back = _misplaced_marker(src, ln)
                if back is not None:
                    note = ("   <- you DID write `silent-ok` %d lines above; move it "
                            "directly onto the `except` line or the one right above it"
                            % back)
            print("  %s:%d  %s  ->  %s%s" % (f, ln, func, payload, note))
        return 1
    if sub_added:
        return 1

    removed = sum(base.values()) - sum(now.values())
    if removed > 0:
        print("OK (%d entries; %d fewer than baseline -- run --update to lock it in)"
              % (sum(now.values()), removed) + gate_root.tag(os.path.dirname(BACKEND)))
    else:
        print("OK (%d silent fallbacks, all baselined)" % sum(now.values())
              + gate_root.tag(os.path.dirname(BACKEND)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
