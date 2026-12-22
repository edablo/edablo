#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Gate for bare event handlers with parameters (T1407, KL-687).

`<button onClick={plan}>` hands React's click EVENT to `plan` as its first
argument. That is harmless while `plan` takes nothing -- and turns into a bug
the day `plan` gains an optional first parameter (`plan(orderIds = null)`,
T1372 S1): the event is truthy, passes every guard, and goes out as data.
The symptom is NOT a bad value but NO REQUEST AT ALL (JSON.stringify throws
on the circular fiber before fetch), which reads like caching or timing.
Two sessions hit it independently within a quarter hour; the maintainer asked for
the mechanical half (2026-09-04).

What is counted -- the detectable half, deliberately narrow:
  * a DOM element (lowercase tag: button, input, div, form, ...) with an
    `onXxx={identifier}` attribute -- React DOM ALWAYS passes the event there;
    a component tag (<Select onChange={setMode}>) passes whatever it likes,
    so those are not counted;
  * the identifier is declared IN THE SAME FILE with at least one parameter
    (arrow, async arrow, function, useCallback(...)); an undeclared name
    (a prop, a useState setter, an import) is not resolvable and not counted;
  * the first parameter is not obviously the event: a name in
    {e, ev, evt, event, _e, _ev, _event, _} or one ending in Event/Evt, or a
    destructuring pattern ({ target }) passes.
Everything else is a hit: file:line, the attribute, the declaration.
Fix at the call site (`onClick={() => plan()}`) AND guard in the function
(`Array.isArray(arg)`) -- KL-687. Marker for a justified case:
`edablo-lint-allow-handler` on the attribute's line.

Per-file ratchet vs backend/scripts/bare_handlers_baseline.txt (a file may
not exceed its baseline; unlisted = 0). Usage (normally via edablo-lint):
    check_bare_handlers.py --root <repo-root> src/widgets/Foo/index.jsx ...
    check_bare_handlers.py --root <repo-root> --regen
    check_bare_handlers.py --root <repo-root> --report     # every hit, no exit code
Exit: 0 = within baseline, 1 = over it.
"""
import argparse
import os
import re
import sys

BASELINE_NAME = 'bare_handlers_baseline.txt'
ALLOW_MARKER = 'edablo-lint-allow-handler'
ATTR_RE = re.compile(r'\bon[A-Z]\w*\s*=\s*\{\s*([A-Za-z_$][\w$]*)\s*\}')
EVENT_NAMES = {'e', 'ev', 'evt', 'event', '_e', '_ev', '_event', '_'}
IDENT = r'[A-Za-z_$][\w$]*'


def strip_comments(text):
    """Blank // and /* */ comments, keeping line numbers. String-naive on
    purpose: a false hide is possible, a false hit is not."""
    out = []
    in_block = False
    for src in text.split('\n'):
        kept = ''
        i = 0
        while i < len(src):
            if in_block:
                end = src.find('*/', i)
                if end == -1:
                    break
                in_block = False
                i = end + 2
                continue
            opens = src.find('/*', i)
            slash = src.find('//', i)
            while slash > 0 and src[slash - 1] == ':':      # http:// inside a string
                slash = src.find('//', slash + 2)
            if opens != -1 and (slash == -1 or opens < slash):
                kept += src[i:opens]
                in_block = True
                i = opens + 2
            elif slash != -1:
                kept += src[i:slash]
                break
            else:
                kept += src[i:]
                break
        out.append(kept)
    return out


def declared_params(code, name):
    """First declaration of `name` as a function in this file -> its parameter
    list (string), '' for none, None when not declared as a function here."""
    n = re.escape(name)
    pats = [
        r'(?:const|let|var)\s+' + n + r'\s*=\s*(?:useCallback\(\s*)?(?:async\s*)?\(([^()]*(?:\([^()]*\)[^()]*)*)\)\s*=>',
        r'(?:const|let|var)\s+' + n + r'\s*=\s*(?:useCallback\(\s*)?(?:async\s+)?(' + IDENT + r')\s*=>',
        r'(?:async\s+)?function\s+' + n + r'\s*\(([^()]*(?:\([^()]*\)[^()]*)*)\)',
    ]
    for pat in pats:
        m = re.search(pat, code)
        if m:
            return m.group(1).strip()
    return None


def first_param_is_event(params):
    if not params:
        return True                      # no parameters: the event is ignored, fine
    first = params.split(',')[0].strip()
    if first[:1] in '{[':
        return True                      # destructuring the event ({ target }) -- reads it as an event
    if first.startswith('...'):
        return True                      # rest parameter: takes whatever comes, no positional meaning
    name = first.split('=')[0].split(':')[0].strip()
    if name in EVENT_NAMES or name.endswith('Event') or name.endswith('Evt'):
        return True
    return False


def owning_tag(code, pos):
    """Tag name of the JSX element whose open tag contains position `pos`, or
    None. Walks back to the nearest `<name` that is not closed before `pos`
    (brace-aware enough for attribute expressions)."""
    depth = 0
    i = pos - 1
    while i >= 0:
        ch = code[i]
        if ch == '}':
            depth += 1
        elif ch == '{':
            if depth == 0:
                return None              # we are inside an expression, not an open tag
            depth -= 1
        elif ch == '>' and depth == 0:
            return None                  # previous tag closed before us
        elif ch == '<' and depth == 0:
            m = re.match(r'<([A-Za-z][\w.]*)', code[i:i + 80])
            return m.group(1) if m else None
        i -= 1
    return None


def scan(abs_path):
    with open(abs_path, encoding='utf-8') as fh:
        raw = fh.read()
    raw_lines = raw.split('\n')
    code_lines = strip_comments(raw)
    code = '\n'.join(code_lines)
    hits = []
    for m in ATTR_RE.finditer(code):
        line_no = code.count('\n', 0, m.start()) + 1
        if ALLOW_MARKER in raw_lines[line_no - 1]:
            continue
        tag = owning_tag(code, m.start())
        if not tag or not tag[0].islower():
            continue                     # component prop: the callee decides what it passes
        name = m.group(1)
        params = declared_params(code, name)
        if params is None or first_param_is_event(params):
            continue
        hits.append((line_no, '<%s %s>' % (tag, m.group(0).replace(' ', '')), '%s(%s)' % (name, params[:60])))
    return hits


def normalise(root, spelling):
    path = spelling
    if os.path.isabs(path):
        path = os.path.relpath(path, root)
    for prefix in ('frontend/', './'):
        if path.startswith(prefix):
            path = path[len(prefix):]
    return path


def load_baseline(path):
    counts = {}
    if not os.path.exists(path):
        return counts
    with open(path, encoding='utf-8') as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            count, _, rel = line.partition(' ')
            counts[rel.strip()] = int(count)
    return counts


def all_frontend_files(root):
    base = os.path.join(root, 'frontend', 'src')
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = [d for d in dirnames if d != 'node_modules']
        for name in sorted(filenames):
            if name.endswith(('.js', '.jsx')):
                full = os.path.join(dirpath, name)
                yield os.path.relpath(full, os.path.join(root, 'frontend'))


def regen(root, baseline_path):
    rows = []
    for rel in sorted(all_frontend_files(root)):
        hits = scan(os.path.join(root, 'frontend', rel))
        if hits:
            rows.append('%d %s' % (len(hits), rel))
    with open(baseline_path, 'w', encoding='utf-8') as fh:
        fh.write('# check_bare_handlers.py baseline (T1407): per-file count of DOM onXxx={fn}\n'
                 '# where fn is declared here with a non-event first parameter. May shrink,\n'
                 '# never grow. Regenerate ONLY after a migration: --regen\n')
        fh.write('\n'.join(rows) + ('\n' if rows else ''))
    print('check_bare_handlers: baseline written, %d file(s) with hits' % len(rows))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', required=True)
    ap.add_argument('--regen', action='store_true')
    ap.add_argument('--report', action='store_true', help='print every hit in the tree, exit 0')
    ap.add_argument('files', nargs='*')
    args = ap.parse_args()
    root = os.path.abspath(args.root)
    baseline_path = os.path.join(root, 'backend', 'scripts', BASELINE_NAME)
    if args.regen:
        regen(root, baseline_path)
        return 0
    if args.report:
        total = 0
        for rel in sorted(all_frontend_files(root)):
            for ln, attr, decl in scan(os.path.join(root, 'frontend', rel)):
                total += 1
                print('  %s:%d  %s  %s' % (rel, ln, attr, decl))
        print('check_bare_handlers: %d hit(s) in the tree' % total)
        return 0
    baseline = load_baseline(baseline_path)
    # T1661: with no files this reported SUCCESS for zero work, which is
    # indistinguishable from "checked, clean" to every caller that reads an exit
    # code -- and this gate is a candidate for CI, where that would have become a
    # GREEN step that checked nothing. Exit 2 says NO DATA, which is neither pass
    # nor fail. Same fix, same wording as check_color_tokens (T1490); it was made
    # there once and never propagated, which is why three gates answered the same
    # question three different ways. edablo-lint exits before calling any gate
    # when its file list is empty, so the wired-up path is unchanged.
    if not args.files:
        print('check_bare_handlers: no files given -- nothing checked '
              '(pass files, or --regen to rebuild the baseline)', file=sys.stderr)
        return 2

    rels = [normalise(root, f) for f in args.files if f.endswith(('.js', '.jsx'))]
    bad = False
    for rel in rels:
        abs_path = os.path.join(root, 'frontend', rel)
        if not os.path.isfile(abs_path):
            continue
        hits = scan(abs_path)
        allowed = baseline.get(rel, 0)
        if len(hits) > allowed:
            bad = True
            print('check_bare_handlers: %s has %d bare DOM handler(s) with a non-event parameter (baseline %d)'
                  % (rel, len(hits), allowed))
            for ln, attr, decl in hits:
                print('  %s:%d  %s  ->  %s' % (rel, ln, attr, decl))
            print('  React DOM passes the EVENT as the first argument (KL-687). Fix: onClick={() => %s()} at the call site'
                  % hits[0][2].split('(')[0])
            print('  and a type guard inside the function; a justified case takes `%s` on the attribute line.' % ALLOW_MARKER)
    if bad:
        return 1
    print('check_bare_handlers: OK (%d file(s))' % len(rels))
    return 0


if __name__ == '__main__':
    sys.exit(main())
