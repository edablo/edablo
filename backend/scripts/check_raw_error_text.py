#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Gate (T2513): the text of an unexpected exception does not leave the server.

`raise HTTPException(502, f"Upload failed: {e}")` hands the caller whatever the library
wrote: internal addresses, SQL, file paths. public_errors.public_text passes our own
sentences on, logs the rest and answers a general one.

Flagged, inside an `except` for a broad or library class (`Exception`, `OSError`, a
psycopg2 / requests / urllib error ...), where the exception is turned into text:
  - in HTTPException(...),
  - in a returned value or under an answer key ("error", "detail", "message", "msg", "reason"),
and anywhere, in HTTPException(...): the body another service sent (`resp.text`,
`e.read()`, `.stderr`).
Not flagged: logging, and `str(e) if isinstance(e, OurError) else ...`.

Deliberate? `# raw-error-ok: <reason>` on the line or the one above.

  python3 backend/scripts/check_raw_error_text.py [--root R] [files...]
With files named only those block; anything else is printed as context.
"""
import ast
import os
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
MARKER = "raw-error-ok:"
_FOREIGN = {"Exception", "BaseException", "OSError", "IOError", "RuntimeError", "KeyError", "TypeError",
            "AttributeError", "TimeoutError", "ConnectionError", "PgError", "Error", "DatabaseError",
            "OperationalError", "RequestException", "URLError", "HTTPError", "CalledProcessError",
            "SubprocessError", "JSONDecodeError", "APIError"}
_KEYS = {"error", "detail", "message", "msg", "reason"}
_LOGGERS = {"swallow", "swallowed", "print", "log", "warning", "error", "info", "exception", "debug",
            "public_text", "public_error"}
_BODY_ATTRS = {"text", "stderr", "stdout"}


def _name(node):
    return getattr(node, "id", None) or getattr(node, "attr", None) or ""


def _foreign(handler):
    t = handler.type
    if t is None:
        return True
    return any(_name(e) in _FOREIGN for e in (t.elts if isinstance(t, ast.Tuple) else [t]))


def _is_logger(call):
    return _name(call.func) in _LOGGERS


def _walk(node):
    """ast.walk without what goes to a log and without an own-class check."""
    if isinstance(node, ast.Call) and _is_logger(node):
        return
    if isinstance(node, ast.IfExp) and isinstance(node.test, ast.Call) and _name(node.test.func) == "isinstance":
        yield from _walk(node.orelse)
        return
    yield node
    for c in ast.iter_child_nodes(node):
        yield from _walk(c)


def _renders(node, exc):
    """The exception as text: str(e), repr(e), f"{e}", "%s" % e, e.args."""
    for n in _walk(node):
        if isinstance(n, ast.Call) and _name(n.func) in ("str", "repr") and n.args and _name(n.args[0]) == exc \
                and isinstance(n.args[0], ast.Name):
            return True
        if isinstance(n, ast.FormattedValue) and isinstance(n.value, ast.Name) and n.value.id == exc:
            return True
        if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Mod):
            args = n.right.elts if isinstance(n.right, ast.Tuple) else [n.right]
            if any(isinstance(a, ast.Name) and a.id == exc for a in args):
                return True
        if isinstance(n, ast.Attribute) and n.attr == "args" and isinstance(n.value, ast.Name) and n.value.id == exc:
            return True
    return False


def _foreign_body(node):
    for n in _walk(node):
        if isinstance(n, ast.Attribute) and n.attr in _BODY_ATTRS and isinstance(n.ctx, ast.Load):
            return True
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "read":
            return True
    return False


def _answers(node):
    """(line, expression) of what this statement tree sends out."""
    for n in _walk(node):
        if isinstance(n, ast.Call) and _name(n.func).endswith("HTTPException"):
            yield n.lineno, n
        elif isinstance(n, ast.Return) and n.value is not None:
            yield n.lineno, n.value
        elif isinstance(n, ast.Dict):
            for k, v in zip(n.keys, n.values):
                if isinstance(k, ast.Constant) and k.value in _KEYS:
                    yield v.lineno, v
        elif isinstance(n, ast.keyword) and n.arg in _KEYS:
            yield n.value.lineno, n.value


def scan(source):
    """[(line, what)]"""
    lines, hits, tree = source.splitlines(), {}, ast.parse(source)

    def add(line, what):
        if MARKER not in " ".join(lines[max(0, line - 2):line]):
            hits.setdefault(line, what)
    for n in ast.walk(tree):
        if isinstance(n, ast.ExceptHandler) and n.name and _foreign(n):
            for st in n.body:
                for line, expr in _answers(st):
                    if _renders(expr, n.name):
                        add(line, "the text of `%s`" % n.name)
        elif isinstance(n, ast.Call) and _name(n.func) == "HTTPException" and _foreign_body(n):
            add(n.lineno, "the answer of another service")
    return sorted(hits.items())


def main(argv):
    root = os.path.dirname(os.path.dirname(HERE))
    if "--root" in argv:
        i = argv.index("--root")
        root = os.path.realpath(argv[i + 1])
        del argv[i:i + 2]
    backend = os.path.join(root, "backend")
    if not os.path.isdir(backend):
        print("no backend/ under %s -- nothing checked" % root)
        return 2
    named = {os.path.realpath(f if os.path.isabs(f) else os.path.join(root, f)) for f in argv}
    files = sorted(f for f in os.listdir(backend) if f.endswith(".py"))
    if not files:
        print("check_raw_error_text: no backend files under %s" % root)
        return 2
    bad = 0
    for f in files:
        path = os.path.join(backend, f)
        with open(path, encoding="utf-8") as fh:
            hits = scan(fh.read())
        for line, what in hits:
            blocks = not named or os.path.realpath(path) in named
            bad += blocks
            print("%s backend/%s:%d %s" % ("FAIL" if blocks else "note", f, line, what))
    if bad:
        print("check_raw_error_text: %d answer(s) carry a raw error. Use public_errors.public_text, or "
              "`# raw-error-ok: <reason>` when the reader must see it." % bad)
        return 1
    print("check_raw_error_text: OK (%d files in %s)" % (len(files), backend))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
