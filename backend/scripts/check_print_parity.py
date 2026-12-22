#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/check_print_parity.py -- T1550: a type that renders on screen
but has no painter in the PDF pipeline does not pass.

WHY THIS EXISTS. Three audits in a row found the same class: a widget or a view
type works on screen and then prints as nothing, or prints without its filters or
its colours. The reason is structural, not careless -- the list of types lives on
the FRONT (VIEW_RENDERERS, WIDGET_REGISTRY, RECORD_WIDGET_TYPES) and the list of
painters lives in the BACK (pdf_widget, pdf_instruments, pdf_views/pdf_render,
pdf_record), and nothing has ever compared them. Adding a view type is a
one-line change on each side, so forgetting the second line produces no error
anywhere: the reader gets a blank box or a placeholder about the wrong thing
(KL-700), and only a human comparing two files across the stack can see it.

WHAT IT COMPARES (pure text -- no imports of app code, no server, no browser):
  1. every view type in VIEW_RENDERERS reaches a painter -- either an arm of
     _render_view, or the instrument redirect (_INSTRUMENT_VIEW_KINDS), which is
     how scheduler and matrix are painted;
  2. every page widget type in WIDGET_REGISTRY reaches one -- an explicit arm of
     render_widget, or the instrument registry it falls through to;
  3. every record widget type in RECORD_WIDGET_TYPES reaches an arm of
     _render_record_widget;
  4. the reverse: an instrument painter whose type no longer exists on the front
     is dead code pretending to be coverage.

TWO WAYS A GAP IS ALLOWED, and they mean different things:
  * EXCUSED (in this file) -- a DECISION: this type is not printed, on purpose,
    and here is why. "Not printed" is a legitimate answer; nobody having decided
    is not.
  * the BASELINE file -- a KNOWN GAP someone already owns, with its ticket number.
    It may only ever SHRINK: an entry that is no longer a gap is an ERROR, so the
    ticket that adds the painter is forced to delete its line instead of leaving a
    permanent excuse behind. This exists so one open gap cannot redden CI for
    every other session, and so it stays counted rather than forgotten.

WHY IT READS REGISTRIES AND NOT FUNCTION NAMES: a painter renamed or moved
between modules must not break this gate, and a type added to a registry must
break it. So the left side is always a registry and the right side is always the
dispatch that consumes it.

Usage: check_print_parity.py --root <abs path to the tree you are committing>
--root is REQUIRED and must be absolute: a gate that derives its target from its
own __file__ checks the tree the SCRIPT sits in, not the one you are committing,
and passes while the tree in your hand is broken (KL-704, KL-701).
"""
import argparse
import os
import re
import sys

BASELINE = 'backend/scripts/print_parity_baseline.txt'

# ── exceptions: a type that legitimately has no painter, and why ─────────────
# Keyed by (surface, type) so the same name on two surfaces is decided twice.
EXCUSED = {
    ('widget', 'activity'): "deliberately not printed (T1537): the maintainer's decision of 2026-09-08 "
                            "covered the endpoint and the widget and did NOT include print; the audit "
                            "proposed pdf_widget and it stayed a proposal. A stream is also a view of a "
                            "MOMENT -- paper would carry a timestamp nobody can refresh. If print is "
                            "wanted later it is a new ticket, and this line is what it deletes",
    ('widget', 'section_header'): "a section's own chrome, drawn by the section builder in "
                                  "pdf_render, never as a widget body",
    ('record', 'section_header'): "same -- record sections draw their own header",
    ('record', 'comments'): "deliberately not printed: comments are a conversation, not record "
                            "content; decided here so the next reader sees a decision, not a hole",
}


def _read(root, rel):
    p = os.path.join(root, rel)
    with open(p, encoding='utf-8') as fh:
        return fh.read()


def _brace_block(src, opener):
    """Text between `opener` and the matching close, by brace depth -- so a nested
    object literal inside a registry does not end the block early."""
    i = src.find(opener)
    if i < 0:
        return ''
    i += len(opener)
    depth, out = 1, []
    for ch in src[i:]:
        if ch in '{[':
            depth += 1
        elif ch in '}]':
            depth -= 1
            if depth == 0:
                break
        out.append(ch)
    return ''.join(out)


def _top_keys(block):
    """Keys at depth 0 of an object literal -- `foo:` but not the `bar:` inside it."""
    keys, depth, i = [], 0, 0
    for m in re.finditer(r"[{}\[\]]|^[ \t]*([A-Za-z_][A-Za-z0-9_]*)\s*:", block, re.M):
        if m.group(0) in '{[':
            depth += 1
        elif m.group(0) in '}]':
            depth -= 1
        elif m.group(1) and depth == 0:
            keys.append(m.group(1))
    return keys


def _py_func(src, name):
    """Body of a top-level `def name(` up to the next top-level def/class. Python
    has no braces, so _brace_block would run to EOF here and quietly widen the
    search to the whole module -- a gate reading MORE than it claims to read."""
    m = re.search(r'^def %s\(' % re.escape(name), src, re.M)
    if not m:
        return ''
    rest = src[m.end():]
    nxt = re.search(r'^(?:def |class |@)', rest, re.M)
    return rest[:nxt.start()] if nxt else rest


def _quoted(text):
    return set(re.findall(r"'([a-z_]+)'", text)) | set(re.findall(r'"([a-z_]+)"', text))


def _arms(body, var):
    """Types dispatched by `var` in a branch that actually RETURNS something.

    The `return` requirement is not pedantry, and the gate's own control run is
    what put it here: without it, `if card.get('photoFieldId') and vt in ('list',
    'gallery', 'kanban', 'miniatures', 'tree'):` -- a PHOTO PREFETCH, not a
    painter -- counted as coverage for five view types, and deleting the real
    `tree` arm left the gate green. A test that only ADDED an unpainted type
    would never have shown it; the one that DELETED a painter did.

    The branch is taken by indentation, so an arm whose return sits many lines
    below its condition (render_widget's `data` arm, with a placeholder decision
    in between) still counts.
    """
    found, lines = set(), body.split('\n')
    cond = re.compile(r"\b%s\s*(?:==\s*'([a-z_]*)'|in\s*\(([^)]*)\))" % re.escape(var))
    for i, line in enumerate(lines):
        m = cond.search(line)
        if not m or not line.lstrip().startswith(('if ', 'elif ')):
            continue
        names = {m.group(1)} if m.group(1) is not None else _quoted(m.group(2) or '')
        indent = len(line) - len(line.lstrip())
        block = [line[m.end():]]
        for nxt in lines[i + 1:]:
            if nxt.strip() and (len(nxt) - len(nxt.lstrip())) <= indent:
                break
            block.append(nxt)
        if re.search(r'\breturn\b', '\n'.join(block)):
            found |= names
    found.discard('')
    return found


def _instrument_view_kinds(widget_src, instruments):
    """The set pdf_widget routes through the instrument registry, in EITHER shape
    it is allowed to take.

    It started as a hand-written literal, `frozenset({'scheduler', 'matrix'})`.
    T1444 derives it instead -- `frozenset(_INSTRUMENTS)` -- for the reason this
    whole gate exists: a hand-written list is correct on the day it is written and
    silently wrong on the day a seventh instrument becomes a view type (KL-700).
    Both spellings are legitimate, so this reads both rather than pinning the file
    to the one it happened to have when the gate was written. A gate that forces
    code to stay hand-maintained so the gate can keep parsing it has the
    relationship backwards -- and that is exactly what nearly happened: the other
    session found this by RUNNING the gate's test before pushing, not by reading
    the gate.

    Anything else REFUSES and names this contract, instead of an AttributeError
    about a NoneType: the reader must be able to tell "the shape I read changed"
    from "the gate broke".
    """
    if '_INSTRUMENT_VIEW_KINDS' not in widget_src:
        return set()
    m = re.search(r'_INSTRUMENT_VIEW_KINDS\s*=\s*frozenset\(\{(.*?)\}\)', widget_src, re.S)
    if m:
        return _quoted(m.group(1))                      # literal set
    if re.search(r'_INSTRUMENT_VIEW_KINDS\s*=\s*frozenset\(\s*_INSTRUMENTS\s*\)', widget_src):
        return set(instruments)                         # derived from the registry
    raise ValueError("_INSTRUMENT_VIEW_KINDS in pdf_widget.py is written in a shape this gate "
                     "does not read: it accepts frozenset({'a', 'b'}) or frozenset(_INSTRUMENTS). "
                     "Teach it the new shape here rather than un-writing the code.")


def _read_opt(root, rel):
    """The file's text, or '' when it is absent. Only for a module this gate MAY
    look in but does not require -- a missing required file must still raise."""
    try:
        return _read(root, rel)
    # This reader is only used for a module the gate MAY look in; a required file
    # still goes through _read and raises.
    # silent-ok: absence IS the answer here
    except Exception:                       # noqa: BLE001
        return ''


def _find_func(name, candidates):
    """(path, source-of-the-function) for the first candidate module that defines it.
    T1481: the gate names a FUNCTION and searches for its module, never the other way
    round -- a painter that moves file must not redden CI for everyone."""
    for path, src in candidates:
        fn = _py_func(src, name)
        if fn:
            return path, fn
    return candidates[0][0], None


def collect(root):
    """-> (surfaces, painters) ready to compare. Every entry names the file it came
    from, so a failure says where to look on BOTH sides."""
    vr = _read(root, 'frontend/src/widgets/viewRenderers.js')
    reg = _read(root, 'frontend/src/widgets/registry.js')
    schema = _read(root, 'backend/recordlayout_schema.py')
    inst = _read(root, 'backend/pdf_instruments.py')
    widget = _read(root, 'backend/pdf_widget.py')
    render = _read(root, 'backend/pdf_render.py')
    record = _read(root, 'backend/pdf_record.py')

    views = _top_keys(_brace_block(vr, 'export const VIEW_RENDERERS = {'))
    widgets = _top_keys(_brace_block(reg, 'export const WIDGET_REGISTRY = {'))
    m = re.search(r'RECORD_WIDGET_TYPES\s*=\s*\{(.*?)\}', schema, re.S)
    records = sorted(_quoted(m.group(1))) if m else []

    instruments = set(re.findall(r"^\s*'([a-z_]+)':\s*_Instrument\(",
                                 _brace_block(inst, '_INSTRUMENTS = {'), re.M))
    inst_views = _instrument_view_kinds(widget, instruments)

    # T1481: _render_view moved from pdf_render to pdf_widget, next to the widget
    # dispatch. This gate's own rule is that a painter moving between modules must
    # not break it, and it broke anyway, because the module was named here rather
    # than searched. So SEARCH: whichever print module defines the dispatch owns it.
    view_src, view_fn = _find_func('_render_view', (('backend/pdf_widget.py', widget),
                                                    ('backend/pdf_render.py', render),
                                                    ('backend/pdf_views.py', _read_opt(root, 'backend/pdf_views.py'))))
    widget_fn = _py_func(widget, 'render_widget')
    record_fn = _py_func(record, '_render_record_widget')
    if not (view_fn and widget_fn and record_fn):
        raise AttributeError('dispatch function not found (_render_view / render_widget / '
                             '_render_record_widget) -- renamed, or moved to a module this '
                             'gate does not read (it looks for _render_view in pdf_widget, '
                             'pdf_render and pdf_views)')
    view_arms = _arms(view_fn, 'vt')
    view_arms.add('table')          # the '' / unknown default IS the table painter
    widget_arms = _arms(widget_fn, 'wtype')
    record_arms = _arms(record_fn, 'wtype')

    surfaces = {
        'view': (views, 'frontend/src/widgets/viewRenderers.js', view_arms | (inst_views & instruments),
                 '%s._render_view (+ the instrument redirect)'
                 % os.path.basename(view_src)[:-3]),
        'widget': (widgets, 'frontend/src/widgets/registry.js', widget_arms | instruments,
                   'pdf_widget.render_widget (+ pdf_instruments._INSTRUMENTS)'),
        'record': (records, 'backend/recordlayout_schema.py', record_arms,
                   'pdf_record._render_record_widget'),
    }
    return surfaces, instruments, set(views) | set(widgets)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--root', required=True,
                    help='ABSOLUTE path of the tree to check (never derived from __file__)')
    ap.add_argument('files', nargs='*', help='ignored: this gate is tree-wide')
    args = ap.parse_args()

    root = args.root
    if not os.path.isabs(root):
        print('check_print_parity: --root must be ABSOLUTE, got %r -- a relative root '
              'resolves against the CALLER cwd and silently checks another tree (KL-704)' % root)
        return 2
    if not os.path.isdir(root):
        print('check_print_parity: --root %s is not a directory' % root)
        return 2

    try:
        surfaces, instruments, front_types = collect(root)
    except ValueError as exc:
        # A CONTRACT this gate reads changed shape -- not a failure of the gate.
        # Reported apart from the I/O case so the reader knows which of the two it is.
        print('check_print_parity: %s' % exc)
        return 2
    except (OSError, AttributeError) as exc:
        print('check_print_parity: cannot read the registries under %s (%s) -- '
              'refusing to report OK on files it never opened' % (root, exc))
        return 2

    # The baseline is read from --root, like everything else: reading it relative to
    # this script would pair one tree's registries with another tree's baseline.
    base_path = os.path.join(root, BASELINE)
    baselined = {}
    if os.path.exists(base_path):
        with open(base_path, encoding='utf-8') as fh:
            for line in fh:
                line = line.strip()
                if not line or line.startswith('#'):
                    continue
                key, _, why = line.partition('#')
                baselined[key.strip()] = why.strip()

    problems, compared, used = [], 0, set()
    for surface, (types, where, covered, painter) in surfaces.items():
        if not types:
            print('check_print_parity: found NO %s types in %s -- the registry moved or '
                  'the pattern rotted; a gate that compares nothing is not a passing gate'
                  % (surface, where))
            return 2
        for t in types:
            compared += 1
            if t in covered:
                continue
            if (surface, t) in EXCUSED:
                continue
            key = '%s:%s' % (surface, t)
            if key in baselined:
                used.add(key)
                continue
            problems.append('%s type %r (%s) has no painter in %s'
                            % (surface, t, where, painter))

    for t in sorted(instruments):
        compared += 1
        if t not in front_types:
            problems.append('instrument painter %r (pdf_instruments._INSTRUMENTS) matches no '
                            'type on the front -- dead painter, or the type was renamed' % t)

    for k in EXCUSED:
        if k[0] not in surfaces:
            problems.append('EXCUSED names surface %r, which this gate does not check' % k[0])
        elif k[1] not in surfaces[k[0]][0]:
            problems.append('EXCUSED lists %s type %r, which no longer exists -- drop the exception '
                            'so it cannot excuse a future type of the same name' % (k[0], k[1]))
        elif k[1] in surfaces[k[0]][2]:
            problems.append('EXCUSED lists %s type %r, but a painter DOES handle it -- an unneeded '
                            'exception would silently excuse the type if that arm were removed'
                            % (k[0], k[1]))

    for key in sorted(set(baselined) - used):
        problems.append('the baseline still lists %r, which is NO LONGER a gap -- delete that line '
                        'from %s. The baseline shrinks only; a stale entry would excuse the same '
                        'type forever if it ever came back.' % (key, BASELINE))

    if problems:
        print('check_print_parity: %d problem(s) across %d type(s)' % (len(problems), compared))
        for p in problems:
            print('  - ' + p)
        print('\nA type that renders on screen and has no painter prints as a blank box or a\n'
              'placeholder about the wrong cause. Add the painter, or add the type to EXCUSED\n'
              'in this file WITH THE REASON.')
        return 1

    print('check_print_parity: OK (%d type(s) compared across %d surface(s), %d instrument painter(s), '
          '%d documented exception(s), %d baselined gap(s)) in %s'
          % (compared, len(surfaces), len(instruments), len(EXCUSED), len(used), root))
    for key in sorted(used):
        print('    still missing a painter: %s  # %s' % (key, baselined[key]))
    return 0


if __name__ == '__main__':
    sys.exit(main())
