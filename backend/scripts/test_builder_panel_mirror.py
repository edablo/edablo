#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2089 (AI Builder A+): the widget designer and the builder schema describe the
SAME config keys.

test_builder_schema.py (T2069) mirrors the schema against registry.js and
viewTypes.js -- which TYPES exist. This is the other half: which KEYS a type's
config has. The designer (components/WidgetConfigPanel.jsx and its chapters) is
where a key is born, so a chapter that starts writing `fooBar` while
backend/schemas/ never hears of it gives an AI that does not know the setting
and a strict validator that REFUSES every config carrying it. Nobody notices:
the designer keeps working, only the AI path quietly degrades.

HOW THE KEYS ARE COLLECTED -- read from the code, not from a second list
(the ticket's condition; decision recorded in T2089):

  * WRITES. Every chapter receives the panel's patch sink as `ch` and emits a
    FLAT patch: `ch({ key: v })`. The other sinks are the panel's own
    (`applyChange`), MasterDetailConfig's (`onPatch`, `chEnv`, `chFlat`) and
    ColumnsSection's debounce (`debouncedCh`). The test reads the top-level keys
    of every object literal passed to one of them. Computed writes
    (`ch({ [row.key]: v })`, `{ [row.permKey]: ... }`) read their keys from
    `key: '...'` / `permKey: '...'` literals in the same file and in the
    modules it imports -- that is where InteractionsTab's specs live.
    `handleSizeChange('rowHeight', ...)` is the one string-keyed setter.
  * WHICH TYPE A COMPONENT BELONGS TO. The unit is a top-level declaration,
    not a file: DisplayTabs.jsx alone holds the Display chapter of the table,
    the stat and the image (file-level attribution leaked every key to every
    type on the first run). Roots come from the panel's own dispatch tables:
    RICH, SIMPLE, METRICS_CFG, GROUPING_CFG in WidgetConfigPanel.jsx and
    DISPLAY_CFG_BY_WIDGET / DISPLAY_CFG_BY_VIEW / DISPLAY_CFG_DEFAULT in
    viewDisplayCfgs/index.js. A root keeps its type through the components it
    renders (`<X`, and inside components/widgetConfig/ also components and
    specs handed over by name); a component the panel reaches WITHOUT passing a
    root is SHARED (CommonFields, InteractionsTab, ColorsTab...) and its keys
    are checked against every covered schema plus the section header. Roots and
    widget directories of types outside the contract (map, scanner, timer...,
    timeline...) are cut off -- exactly the set in widgets/_not_covered.json.
  * THE ENVELOPE. A table widget's chapters write the same flat patch; the
    panel routes it (envelopeMachinery.applyEnvelopePatch): tableId ->
    shared.tableId, filters -> shared.developerFilter, ownerOnly/visibleTo ->
    shared.permissions, frameStyle/bgColor/print -> shared, visibleWhen ->
    config, setupSort -> views[].sort, grouping -> views[].group, everything else
    -> views[].typeConfig. The ROUTE table is read from that file, and the
    schema's flat key set is built through it. master_detail stores the same
    envelope under config.envelope, so its flat keys are its own config keys
    plus the table's.

THE TWO DIRECTIONS (each message names type, file and key):
  PANEL -> SCHEMA: a key a chapter writes for a type is not a key of that
    type's schema. The AI does not know it, strict validation refuses it.
  SCHEMA -> PANEL: a schema key (not readOnly) that no chapter reachable for
    that type writes. The AI is offered a setting no person can see or undo
    in the designer -- or the schema invented a key.

ONE LEVEL DOWN (T2148, audit S-32). All of the above reads the TOP-LEVEL keys of a
patch, so `pdf.labels` (T2055) passed: the designer writes `pdf`, the schema has
`pdf`, and the schema's `pdf` is closed and refuses `labels`. A nested key reaches
the sink three ways, and all three are followed: a literal (`ch({ pdf: { a: 1 } })`),
a setter (`const set = p => ch({ goal: { ...goal, ...p } })`, then `set({ a: 1 })`),
and a host (`<PdfSettingsBlock onChange={p => ch({ pdf: { ...c, ...p } })} />`, whose
component says `onChange?.({ a: 1 })`). Judged only where the schema node is CLOSED
(`additionalProperties: false`); an open object says nothing about its keys. Exact
depth is one: `pdf.labels.kind` is not read. A computed `{ [k]: v }` is not read.

ARRAY ELEMENTS AND SHARED FORMATTING (T2264). Everything above reads the patch a
chapter hands the PANEL's sink. A component rendered with a DIFFERENT sink --
`<NumberProgressCfg c={cell} ch={patchCell} />` -- writes into ONE ELEMENT of an array
(slot2Fields[i], lines[i].fields[j]), and its keys were read as top-level keys of the
widget: wrong place, so `progressMax` either went unchecked or needed a blanket
exception (`*.progressMode` was one). That is how slot2Fields[].barColor / progressMax /
numberDisplay stood on pg_c146c5 while the connector cut them. Now:
  * every `<X ... ch={...}>` in the chapters' directory whose `ch` is not the panel's
    own sink is named in CELL_WRITERS (its keys are judged against the element
    schemas listed there, ALL of them) or in SINK_WRAPPERS (the sink is the panel's,
    merely wrapped), each with a reason -- a new one fails the test until it is placed;
  * a cell writer's keys leave the top-level attribution;
  * the copy-format allow-lists (utils/fieldFormat.js for record field widgets,
    utils/widgetFormat.js for page widgets) are keys the panel PASTES -- each must be
    a key of the schema it lands in.

Deliberate differences live in widgets/_not_covered.json under `$panelMirror`,
each with a reason. There is no blanket silencing: an entry names one key.

Pure stdlib, no node, no database.
Run: python3 backend/scripts/test_builder_panel_mirror.py   (exit 0 = all passed)
"""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend import builder_schema as b   # noqa: E402

SRC = os.path.join(ROOT, 'frontend', 'src')
WCP = os.path.join(SRC, 'components', 'WidgetConfigPanel.jsx')
REGISTRY = os.path.join(SRC, 'widgets', 'registry.js')
DISPLAY_INDEX = os.path.join(SRC, 'components', 'widgetConfig', 'viewDisplayCfgs', 'index.js')
ENVELOPE = os.path.join(SRC, 'components', 'widgetConfig', 'envelopeMachinery.js')
# value edges (a spec handing over a component or a helper by name) are followed
# only inside the chapters' own directory -- unrestricted, they walked the whole app
CONFIG_AREA = os.path.join(SRC, 'components', 'widgetConfig') + os.sep

FAILS = []


def check(name, cond, detail=None):
    print(('PASS ' if cond else 'FAIL ') + name)
    if not cond:
        FAILS.append(name)
        for line in detail or []:
            print('      ' + line)


def rel(path):
    return os.path.relpath(path, ROOT)


_READ = {}


def read(path):
    if path not in _READ:
        with open(path, encoding='utf-8') as f:
            _READ[path] = f.read()
    return _READ[path]


# ── import graph ─────────────────────────────────────────────────────────

# `import X, { a, b } from './m'` and the re-export `export { a } from './m'`
# (DisplayTabs re-exports InteractionsTab -- missing that edge hid every
# Interactions key from the walk on the first run)
_IMPORT = re.compile(r'''^\s*(?:import|export)\s+(?:([\w$]+)\s*,?\s*)?(?:\{([^}]*)\}\s*)?(?:\*\s*)?(?:from\s+)?['"](\.[^'"]+)['"]''', re.M)


def resolve(base_file, spec):
    """'./x' relative to base_file -> an existing .jsx/.js file, or None."""
    p = os.path.normpath(os.path.join(os.path.dirname(base_file), spec))
    for cand in (p, p + '.jsx', p + '.js', os.path.join(p, 'index.jsx'), os.path.join(p, 'index.js')):
        if os.path.isfile(cand):
            return cand
    return None


_IMPORTS = {}


def imports(path):
    """({local name: resolved file}, {every resolved file}) -- cached per file."""
    if path in _IMPORTS:
        return _IMPORTS[path]
    out, files = {}, set()
    src = re.sub(r'//[^\n]*', '', read(path))   # a comment inside `{ a, // why\n b }` would glue names
    for default, named, spec in _IMPORT.findall(src):
        f = resolve(path, spec)
        if not f:
            continue
        files.add(f)
        if default:
            out[default] = f
        for part in (named or '').split(','):
            part = part.strip()
            if not part:
                continue
            name = part.split(' as ')[-1].strip()
            out[name] = f
    _IMPORTS[path] = (out, files)
    return out, files


# ── components, not files ────────────────────────────────────────────────
# DisplayTabs.jsx alone holds the Display chapter of the table, the stat and the
# image, the Colors and Access tabs and more -- a FILE belongs to many types, so
# attributing by file leaked every key to every type on the first run. The unit
# here is a top-level declaration (`function X(`, `const X =`), and an edge is a
# JSX use (`<X`) resolved through the same file or its imports.

_DECL = re.compile(r'^(?:export\s+)?(?:default\s+)?(?:function\s+|const\s+|let\s+)([A-Za-z_$][\w$]*)', re.M)
_JSX = re.compile(r'<([A-Z][\w$]*)\b')
# a component or spec handed over as a VALUE (`{ Extra: CardQuickActionsCfg }`,
# `interactionsFor(...)`) is reached too -- JSX alone missed the Interactions specs
_IDENT = re.compile(r'\b([A-Za-z_$][\w$]*)\b')
_DEFAULT = re.compile(r'^export\s+default\s+(?:function\s+)?([A-Za-z_$][\w$]*)', re.M)

_BLOCKS = {}


def blocks(path):
    """{name: (text, first line)} for every top-level declaration of a file."""
    if path not in _BLOCKS:
        src = read(path)
        marks = [(m.start(), m.group(1)) for m in _DECL.finditer(src)]
        out = {}
        for i, (start, name) in enumerate(marks):
            end = marks[i + 1][0] if i + 1 < len(marks) else len(src)
            out.setdefault(name, (src[start:end], src.count('\n', 0, start) + 1))
        dm = _DEFAULT.search(src)
        if dm and dm.group(1) in out:
            out.setdefault('default', out[dm.group(1)])
        _BLOCKS[path] = out
    return _BLOCKS[path]


def resolve_ident(path, ident):
    """(file, block name) a JSX tag in `path` refers to, or None."""
    if ident in blocks(path):
        return (path, ident)
    names, _ = imports(path)
    f = names.get(ident)
    if not f:
        return None
    bl = blocks(f)
    if ident in bl:
        return (f, ident)
    # `import Foo from './Foo'` -> the default export; `export { X } from` chains
    if 'default' in bl:
        return (f, 'default')
    nested, _ = imports(f)
    if ident in nested:
        g = nested[ident]
        return (g, ident) if ident in blocks(g) else ((g, 'default') if 'default' in blocks(g) else None)
    return None


def _map_literal(src, name):
    """{key: component identifier} from `const NAME = { key: Ident, key: {Cfg: Ident}, key: (p)=><Ident .../> }`."""
    m = re.search(r'\b' + name + r'\s*=\s*\{', src)
    if not m:
        raise SystemExit('could not find %s -- the panel dispatch changed shape; fix the reader '
                         '(a mirror that parses nothing passes everything)' % name)
    i, depth = m.end() - 1, 0
    for j in range(i, len(src)):
        depth += {'{': 1, '}': -1}.get(src[j], 0)
        if depth == 0:
            break
    body = src[i + 1:j]
    out = {}
    for key, rhs in re.findall(r'(?:^|[,{\n])\s*([a-z_]+)\s*:\s*([^,\n]+(?:\{[^}]*\})?)', body):
        ident = re.search(r'Cfg:\s*([A-Z][\w]*)', rhs) or re.search(r'<([A-Z][\w]*)', rhs) \
            or re.match(r'\s*([A-Z][\w]*)', rhs)
        if ident:
            out[key] = ident.group(1)
    if not out:
        raise SystemExit('%s parsed empty -- fix the reader' % name)
    return out


def covered_kinds():
    """(widget types with a schema, view types the table schema allows)."""
    widgets = set(b.widget_kinds())
    table = b.load_schema('table')
    views = set(table['properties']['views']['items']['properties']['type'].get('enum', []))
    return widgets, views


def roots():
    """({(file, block): set(kind)}, set of roots of UNCOVERED types) -- every
    component the panel dispatches BY TYPE, read from its own dispatch tables."""
    widgets, views = covered_kinds()
    typed, uncovered = {}, set()
    wcp_src, idx_src = read(WCP), read(DISPLAY_INDEX)
    tables = [(WCP, wcp_src, 'RICH', 'widget'), (WCP, wcp_src, 'METRICS_CFG', 'widget'),
              (WCP, wcp_src, 'GROUPING_CFG', 'widget'), (WCP, wcp_src, 'SIMPLE', 'widget'),
              (DISPLAY_INDEX, idx_src, 'DISPLAY_CFG_BY_WIDGET', 'widget'),
              (DISPLAY_INDEX, idx_src, 'DISPLAY_CFG_BY_VIEW', 'view')]
    for path, src, name, axis in tables:
        for t, ident in _map_literal(src, name).items():
            node = resolve_ident(path, ident)
            if not node:
                raise SystemExit('%s.%s -> %s does not resolve to a component' % (name, t, ident))
            if axis == 'widget':
                kind = t if t in widgets else None
            else:
                kind = 'table' if t in views else None
            if kind:
                typed.setdefault(node, set()).add(kind)
            else:
                uncovered.add(node)
    m = re.search(r'DISPLAY_CFG_DEFAULT\s*=\s*\{\s*Cfg:\s*(\w+)', idx_src)
    node = resolve_ident(DISPLAY_INDEX, m.group(1)) if m else None
    if not node:
        raise SystemExit('DISPLAY_CFG_DEFAULT does not resolve -- fix the reader')
    typed.setdefault(node, set()).add('table')
    return typed, uncovered - set(typed)


def uncovered_dirs():
    """Directories of the registry types OUTSIDE the contract (widgets/Scanner/...).
    Their setup blocks can be reached through a shared spec -- the Interactions
    spec hands the scanner's ScannerOnHitCfg over by value -- and must not be
    counted as the panel writing a key for a covered type."""
    widgets, _ = covered_kinds()
    src = read(REGISTRY)
    names, _ = imports(REGISTRY)
    out, want = set(), 0
    for wtype, comp in re.findall(r'^  ([a-z_]+): \{\s*\n\s*component:\s*(\w+)', src, re.M):
        if wtype not in widgets:
            want += 1
            if comp in names:
                out.add(os.path.dirname(names[comp]) + os.sep)
    # T2121: was `< 5`, which only held while most types were outside the
    # contract. The reader is broken when an uncovered type's component does not
    # resolve to a directory -- or when it finds no registry entry at all.
    if not want or len(out) < want:
        raise SystemExit('registry.js gave %d uncovered widget dirs for %d uncovered types -- fix the reader'
                         % (len(out), want))
    return out


_UNCOVERED_DIRS = []


def _outside(path):
    if not _UNCOVERED_DIRS:
        _UNCOVERED_DIRS.extend(sorted(uncovered_dirs()))
    return any(path.startswith(d) for d in _UNCOVERED_DIRS)


def _walk(start, barrier):
    seen, todo = set(), [start]
    while todo:
        node = todo.pop()
        if node in seen:
            continue
        seen.add(node)
        f, name = node
        text = blocks(f).get(name, ('', 0))[0]
        for ident in set(_JSX.findall(text)):
            nxt = resolve_ident(f, ident)
            if nxt and nxt not in barrier and nxt[0].startswith(SRC) and not _outside(nxt[0]):
                todo.append(nxt)
        for ident in set(_IDENT.findall(text)) - set(_JSX.findall(text)):
            nxt = resolve_ident(f, ident)
            if nxt and nxt not in barrier and nxt[0].startswith(CONFIG_AREA):
                todo.append(nxt)
    return seen


def classify():
    """{(file, block): set(kind)}; an empty set = SHARED (the panel reaches it
    without passing a typed root -- CommonFields, InteractionsTab, ColorsTab...)."""
    typed, uncovered = roots()
    stop = set(typed) | uncovered
    panel = [(WCP, n) for n in blocks(WCP)]
    shared = set()
    for node in panel:
        shared |= _walk(node, stop)
    kinds = {}
    for root, ks in typed.items():
        for node in _walk(root, (stop - {root}) | shared):
            kinds.setdefault(node, set()).update(ks)
    for node in shared:
        kinds[node] = set()
    return kinds


# ── what a component writes ──────────────────────────────────────────────

_SINK = re.compile(r'\b(?:ch|applyChange|onPatch|chEnv|chFlat|debouncedCh)\(')
_SIZE = re.compile(r'''handleSizeChange\(\s*['"](\w+)['"]''')
_COMPUTED = re.compile(r'\[\s*(?:[\w.]+\.)?(?:key|permKey)\s*\]\s*:')
_SPEC_KEY = re.compile(r'''\b(?:key|permKey|perms)\s*:\s*['"](\w+)['"]''')


def _top_keys(src, open_brace):
    """Top-level keys of the object literal starting at src[open_brace] == '{'."""
    depth, keys, i, n = 0, [], open_brace, len(src)
    token_start = open_brace + 1
    while i < n:
        c = src[i]
        if c in '\'"`':
            q, i = c, i + 1
            while i < n and src[i] != q:
                i += 2 if src[i] == '\\' else 1
        elif c in '{[(':
            depth += 1
            if depth == 1:
                token_start = i + 1
        elif c in '}])':
            depth -= 1
            if depth == 0:
                keys.append(src[token_start:i])
                break
        elif c == ',' and depth == 1:
            keys.append(src[token_start:i])
            token_start = i + 1
        i += 1
    out = set()
    for item in keys:
        item = item.strip()
        if not item or item.startswith('...') or item.startswith('['):
            continue
        m = re.match(r'''['"]?([A-Za-z_$][\w$]*)['"]?\s*(:|$)''', item)
        if m:
            out.add(m.group(1))
    return out


def _arg_objects(src, start):
    """Positions of the object literals that ARE the call's argument, or a branch
    of it: `ch({a})`, `ch(v ? {a} : {b, c})`. A literal nested deeper (inside a
    function call or another object) is somebody else's value, not the patch."""
    depth, i, n, out = 0, start, len(src), []
    while i < n:
        c = src[i]
        if c in '\'"`':
            q, i = c, i + 1
            while i < n and src[i] != q:
                i += 2 if src[i] == '\\' else 1
        elif c == '{':
            if depth == 0:
                out.append(i)
            depth += 1
        elif c in '([':
            depth += 1
        elif c in '}])':
            if depth == 0:
                break
            depth -= 1
        i += 1
    return out


def writes(node):
    """{key: line} for one component: literal patches, the string-keyed size
    setter, and -- for a computed `{[row.key]: v}` write -- the `key:`/`permKey:`
    literals of its file and the modules that file imports (the specs)."""
    f, name = node
    text, first = blocks(f).get(name, ('', 0))
    out = {}
    for m in _SINK.finditer(text):
        for brace in _arg_objects(text, m.end()):
            for k in _top_keys(text, brace):
                out.setdefault(k, first + text.count('\n', 0, m.start()))
    for m in _SIZE.finditer(text):
        out.setdefault(m.group(1), first + text.count('\n', 0, m.start()))
    cm = _COMPUTED.search(text)
    if cm:
        line = first + text.count('\n', 0, cm.start())
        _, files = imports(f)
        for g in [f] + sorted(files):
            for m in _SPEC_KEY.finditer(read(g)):
                out.setdefault(m.group(1), line)
    return out


# ── one level down: the keys of an object under a patch key (T2148) ──────

_SINKS = r'(?:ch|applyChange|onPatch|chEnv|chFlat|debouncedCh)'
# const NAME = (p) => ch({ parent: { ...x, ...p } })
_SETTER = re.compile(r'\b(\w+)\s*=\s*\(?(\w+)\)?\s*=>\s*' + _SINKS + r'\(\{\s*(\w+)\s*:\s*\{[^{}]*\.\.\.\2\b')
# const set = (patch) => onChange?.(patch)
_PASS = re.compile(r'\b(\w+)\s*=\s*\(?(\w+)\)?\s*=>\s*onChange\??\.?\(\2\)')
# <Comp ... onChange={...}: the handler is read separately, because it may be
# `(p) => ch({ parent: {...} })`, `(p) => setPdf(p)` or plain `setPdf`.
_HOST = re.compile(r'<([A-Z]\w+)\b[^<>]*?onChange=\{([^}]*(?:\{[^}]*(?:\{[^}]*\}[^}]*)*\}[^}]*)*)\}')
_H_INLINE = re.compile(r'^\s*\(?(\w+)\)?\s*=>\s*' + _SINKS + r'\(\{\s*(\w+)\s*:\s*\{[^{}]*\.\.\.\1\b')
_H_CALL = re.compile(r'^\s*\(?(\w+)\)?\s*=>\s*(\w+)\(\1\)\s*$')
_H_NAME = re.compile(r'^\s*(\w+)\s*$')


def _value_braces(src, open_brace):
    """{key: position of its value's '{'} for the object literal at src[open_brace]."""
    depth, i, n, out = 0, open_brace, len(src), {}
    while i < n:
        c = src[i]
        if c in '\'"`':
            q, i = c, i + 1
            while i < n and src[i] != q:
                i += 2 if src[i] == '\\' else 1
        elif c in '{[(':
            depth += 1
        elif c in '}])':
            depth -= 1
            if depth == 0:
                break
        elif c == ':' and depth == 1:
            m = re.search(r'([A-Za-z_$][\w$]*)[\'"]?\s*$', src[max(open_brace, i - 60):i])
            v = i + 1
            while v < n and src[v].isspace():
                v += 1
            if m and v < n and src[v] == '{':
                out[m.group(1)] = v
        i += 1
    return out


def _literal_args(text, callee):
    """(keys, line offset) for every `callee({...})` / `callee?.({...})` in text."""
    for m in re.finditer(r'\b%s\??\.?\(' % re.escape(callee), text):
        for brace in _arg_objects(text, m.end()):
            yield _top_keys(text, brace), text.count('\n', 0, m.start())


def _component_keys(node):
    """What a component hands its `onChange` as a patch: direct literals and those of
    a passthrough setter."""
    f, name = node
    text, first = blocks(f).get(name, ('', 0))
    out = {}
    callees = ['onChange'] + [m.group(1) for m in _PASS.finditer(text)]
    for callee in callees:
        for keys, off in _literal_args(text, callee):
            for k in keys:
                out.setdefault(k, first + off)
    return out


def nested_writes(node):
    """{(parent key, child key): (file label, line)} for one component."""
    f, name = node
    text, first = blocks(f).get(name, ('', 0))
    label = '%s (%s)' % (rel(f), name)
    out = {}
    for m in _SINK.finditer(text):
        for brace in _arg_objects(text, m.end()):
            for parent, vb in _value_braces(text, brace).items():
                for child in _top_keys(text, vb):
                    out.setdefault((parent, child), (label, first + text.count('\n', 0, m.start())))
    setters = {m.group(1): m.group(3) for m in _SETTER.finditer(text)}
    for setter, parent in setters.items():
        for keys, off in _literal_args(text, setter):
            for child in keys:
                out.setdefault((parent, child), (label, first + off))
    for m in _HOST.finditer(text):
        handler = m.group(2)
        hi, hc, hn = _H_INLINE.match(handler), _H_CALL.match(handler), _H_NAME.match(handler)
        parent = hi.group(2) if hi else setters.get(hc.group(2)) if hc else setters.get(hn.group(1)) if hn else None
        target = resolve_ident(f, m.group(1))
        if not parent or not target:
            continue
        for child, line in _component_keys(target).items():
            out.setdefault((parent, child), ('%s (%s)' % (rel(target[0]), target[1]), line))
    return out


def _closed(node):
    return isinstance(node, dict) and node.get('additionalProperties') is False and 'properties' in node


def flat_nodes(kind):
    """{flat key: schema node} -- the same locations flat_keys() reads."""
    s = b.load_schema(kind)
    if kind == 'table':
        shared = _props(s['properties']['shared'])
        view = _props(s['properties']['views']['items'])
        cfg = _props(s['properties']['config'])
        out = dict(_props(view['typeConfig']))
        out.update({'filters': shared.get('developerFilter'), 'print': shared.get('print'),
                    'visibleWhen': cfg.get('visibleWhen'), 'setupSort': view.get('sort'),
                    'grouping': view.get('group')})
        return {k: v for k, v in out.items() if v is not None}
    out = dict(_props(s['properties']['config']))
    if kind == 'master_detail':
        out = {**flat_nodes('table'), **out}
    return out


def nested_gaps(found, nodes_for):
    """Messages for each (parent, child) a closed schema node refuses. A parent no
    schema has is the flat check's finding, not this one's."""
    gaps = {}
    for (parent, child), where in found.items():
        nodes = [n for n in nodes_for(parent)]
        if nodes and all(_closed(n) and child not in n['properties'] for n in nodes):
            gaps['%s.%s' % (parent, child)] = where
    return gaps


# ── the schema side, through the envelope route ──────────────────────────

def envelope_route():
    """{flat key: destination} as written in applyEnvelopePatch."""
    src = read(ENVELOPE)
    m = re.search(r'const route = \(k, v\) => \{(.*?)\n  \};', src, re.S)
    if not m:
        raise SystemExit('could not find route() in %s -- fix the reader' % rel(ENVELOPE))
    out = {}
    for line in m.group(1).splitlines():
        for key in re.findall(r'''k === ['"](\w+)['"]''', line):
            out[key] = line.strip()
        sm = re.search(r'''\[([^\]]*)\]\.includes\(k\)''', line)
        if sm:
            for key in re.findall(r'''['"](\w+)['"]''', sm.group(1)):
                out[key] = line.strip()
    if len(out) < 8:
        raise SystemExit('route() parsed only %d keys -- fix the reader' % len(out))
    return out


def _props(node):
    return (node or {}).get('properties', {})


def flat_keys(kind):
    """{flat key: readOnly} -- what the designer would write for this type."""
    s = b.load_schema(kind)
    if kind == 'table':
        route = envelope_route()
        shared = _props(s['properties']['shared'])
        view = _props(s['properties']['views']['items'])
        cfg = _props(s['properties']['config'])
        out = {k: bool(v.get('readOnly')) for k, v in _props(view['typeConfig']).items()}
        located = {'tableId': shared.get('tableId'), 'filters': shared.get('developerFilter'),
                   'ownerOnly': _props(shared.get('permissions')).get('ownerOnly'),
                   'visibleTo': _props(shared.get('permissions')).get('visibleTo'),
                   'frameStyle': shared.get('frameStyle'), 'bgColor': shared.get('bgColor'),
                   'print': shared.get('print'), 'visibleWhen': cfg.get('visibleWhen'),
                   'setupSort': view.get('sort'), 'grouping': view.get('group')}
        for k, node in located.items():
            if k not in route:
                raise SystemExit('the envelope route no longer has %r -- the mirror must be updated with it' % k)
            if node is not None:
                out[k] = bool(node.get('readOnly'))
        return out
    cfg = _props(s['properties']['config'])
    return {k: bool(v.get('readOnly')) for k, v in cfg.items()}


def accepted_keys(kind):
    """What the PANEL->SCHEMA direction accepts for a type: its own flat keys,
    and for master_detail also the table's -- its left list is a whole table
    envelope stored under config.envelope, written through the same chapters."""
    out = set(flat_keys(kind))
    if kind == 'master_detail':
        out |= set(flat_keys('table'))
    return out


def section_header_keys():
    """Keys of a page section's header (structures/section.json). The section
    chapters (SectionHeaderCfg, section badges, its user filters and visibility
    condition) are reached from the same panel, and write THESE."""
    return set(_props(b.load_schema('section')['properties']['header']))


# ── exceptions ───────────────────────────────────────────────────────────

def exceptions():
    nc = json.load(open(b.NOT_COVERED_FILE, encoding='utf-8'))
    ex = nc.get('$panelMirror', {})
    bad = []
    for direction in ('panelOnly', 'schemaOnly'):
        for key, reason in ex.get(direction, {}).items():
            if not isinstance(reason, str) or len(reason.strip()) < 15:
                bad.append('%s.%s: every exception needs a reason (a sentence)' % (direction, key))
    return ex.get('panelOnly', {}), ex.get('schemaOnly', {}), bad


def _ex_hit(table, kind, key):
    return ('%s.%s' % (kind, key)) in table or ('*.%s' % key) in table


# ── array elements and shared formatting (T2264) ─────────────────────────

def _node_at(kind, path):
    """The expanded schema node at a dotted path of `kind` ('[]' = the items)."""
    n = b.load_schema(kind)
    for part in path.split('.'):
        if part == '[]':
            n = n['items']
        else:
            n = n['properties'][part]
    return n


def _table_tc(path):
    return _node_at('table', 'views.[].typeConfig.' + path)


# component name -> (element schema nodes it writes into, reason, ONLY into elements)
CELL_WRITERS = {
    'NumberProgressCfg': (
        lambda: [_table_tc('slot2Fields.[]'), _table_tc('lines.[].fields.[]'),
                 _node_at('tree', 'config.slot2Fields.[]'),
                 b._expand({"x-use": "record_widget"})['properties']['config']],
        'how ONE placed number shows: a card cell (Slot2FieldsCfg patchCell, GalleryDisplayCfg '
        'patchField) and the record field widget (FieldWidgetDisplayCfg, its own config)', True),
    'StatTileConfig': (
        lambda: [b._expand({"x-use": "stat_when"})['properties']['stat']],
        'the number of a section condition (SectionStatWhenCfg chStat -> header.visibleWhen.stat) and of '
        'a section badge (BadgesTab chStat -> badges[].stat; badges[] items are an OPEN object, nothing is cut). '
        'Also the stat widget\'s own Data chapter with the panel sink, so its keys stay top-level too', False),
}
# host file basename -> {child component: reason} where `ch` wraps the panel's sink
SINK_WRAPPERS = {
    'DisplayTabs.jsx': {'VisibilityTab': 'ViewVisibilityTab drops the legacy roles key on write; same sink'},
    'index.jsx': {'CardQuickActionsCfg': 'interactions spec: ctx.ch IS the panel sink handed to the spec',
                  'ScannerOnHitCfg': 'interactions spec: ctx.ch IS the panel sink (scanner is outside the contract)'},
    'ListLevelsCfg.jsx': {'CardContentCfg': 'writes levels[].card -- `levels` is an OPEN object in the '
                                            'schema (enabled, maxDepth, chain), nothing is cut from it'},
}
# Keys utils/fieldFormat.js pastes onto a record field widget that the record field
# widget does NOT read -- so they are not settings there, and the contract leaves them out.
FMT_NOT_A_SETTING = {
    k: 'number format on a record field comes ONLY from the field (FieldWidget: "Number FORMAT '
       '(prefix/suffix/separator/decimals) comes ONLY from the field"); the paste carries a dead copy'
    for k in ('prefix', 'suffix', 'separator', 'decimals')
}
_CH_PROP = re.compile(r'<([A-Z][\w$]*)\b[^<>]*?\bch=\{([^{}]*(?:\{[^{}]*\}[^{}]*)*)\}')
_PANEL_SINK = re.compile(r'^\s*(?:ch|chEnv|chFlat|onPatch|applyChange|debouncedCh)\s*$')


def cell_hosts():
    """[(file, line, child, handler)] for every non-panel `ch=` in the chapters' directory."""
    out = []
    for dirpath, _d, names in os.walk(CONFIG_AREA):
        for n in sorted(names):
            if not n.endswith('.jsx'):
                continue
            f = os.path.join(dirpath, n)
            src = read(f)
            for m in _CH_PROP.finditer(src):
                if not _PANEL_SINK.match(m.group(2)):
                    out.append((f, src.count('\n', 0, m.start()) + 1, m.group(1), m.group(2).strip()))
    return out


def _array_literal(src, name):
    m = re.search(r'\b' + name + r'\s*=\s*\[(.*?)\]', src, re.S)
    if not m:
        raise SystemExit('could not find %s -- fix the reader' % name)
    return re.findall(r"'(\w+)'", re.sub(r'//[^\n]*', '', m.group(1)))


def field_format_keys():
    """Keys utils/fieldFormat.js pastes onto a record field widget."""
    src = read(os.path.join(SRC, 'utils', 'fieldFormat.js'))
    keys = set(_array_literal(src, 'UNIVERSAL_FMT_KEYS')) | set(_array_literal(src, 'ROLE_FMT_KEYS'))
    m = re.search(r'TYPE_FMT_GROUPS\s*=\s*\{(.*?)\n\};', src, re.S)
    for arr in re.findall(r'keys:\s*\[([^\]]*)\]', m.group(1) if m else ''):
        keys |= set(re.findall(r"'(\w+)'", arr))
    if len(keys) < 15:
        raise SystemExit('fieldFormat.js gave %d keys -- fix the reader' % len(keys))
    return keys


def widget_format_keys():
    """({universal}, {type: keys}, {type: {parent: keys}}) from utils/widgetFormat.js."""
    src = read(os.path.join(SRC, 'utils', 'widgetFormat.js'))
    uni = set(_array_literal(src, 'UNIVERSAL_FMT_KEYS'))
    m = re.search(r'TYPE_FMT_KEYS\s*=\s*\{(.*?)\n\};', src, re.S)
    body = re.sub(r'//[^\n]*', '', m.group(1) if m else '')
    typed = {t: set(re.findall(r"'(\w+)'", arr)) for t, arr in re.findall(r'(\w+):\s*\[([^\]]*)\]', body)}
    m = re.search(r'NESTED_FMT_KEYS\s*=\s*\{(.*?)\n\};', src, re.S)
    nested = {}
    for t, parent, arr in re.findall(r'(\w+):\s*\{\s*(\w+):\s*\[([^\]]*)\]', m.group(1) if m else ''):
        nested.setdefault(t, {})[parent] = set(re.findall(r"'(\w+)'", arr))
    if len(uni) < 5 or len(typed) < 5:
        raise SystemExit('widgetFormat.js parsed too little -- fix the reader')
    return uni, typed, nested


def check_cells_and_formats(kinds_of, accepted, header_keys):
    # (a) every non-panel sink is placed
    unplaced, used = [], set()
    for f, line, child, handler in cell_hosts():
        if child in CELL_WRITERS:
            used.add(child)
            continue
        if child in SINK_WRAPPERS.get(os.path.basename(f), {}):
            continue
        unplaced.append('%s line %d: <%s ch={%s}> writes through a sink that is not the panel\'s -- '
                        'name it in CELL_WRITERS (which element it edits) or SINK_WRAPPERS'
                        % (rel(f), line, child, handler[:60]))
    check('every component writing through its own sink is placed (CELL_WRITERS / SINK_WRAPPERS)',
          not unplaced, unplaced)
    # (b) a cell writer's keys are keys of EVERY element it edits
    bad = []
    for name, (nodes, _why, _only) in sorted(CELL_WRITERS.items()):
        comp = [n for n in kinds_of if n[1] == name or (n[1] == 'default' and
                os.path.splitext(os.path.basename(n[0]))[0] == name)]
        keys = {}
        for n in comp:
            keys.update(writes(n))
        if not keys:
            bad.append('%s: the reader found no write -- fix the reader' % name)
        for node in nodes():
            props = node.get('properties') or {}
            for k, line in sorted(keys.items()):
                if k not in props:
                    bad.append('PANEL->SCHEMA cell: %s line %d writes %r -- not a key of the element (%s)'
                               % (name, line, k, node.get('description', '?')[:50]))
    check('every key a cell writer writes is a key of each element it edits', not bad, bad)
    # control: the element check sees a missing key
    probe = 'progressMaxXyz' not in (CELL_WRITERS['NumberProgressCfg'][0]()[0].get('properties') or {})
    check('control run: a key missing from an element schema is DETECTED', probe)
    # (c) copy-format: record field widgets
    rw = set((b._expand({"x-use": "record_widget"})['properties']['config'].get('properties') or {}))
    miss = sorted(k for k in field_format_keys() if k not in rw and k not in FMT_NOT_A_SETTING)
    stale_fmt = sorted(k for k in FMT_NOT_A_SETTING if k in rw or k not in field_format_keys())
    check('FMT_NOT_A_SETTING holds only keys still pasted and still outside the schema', not stale_fmt, stale_fmt)
    check('every key Copy format pastes onto a record field (utils/fieldFormat.js) is in record_widget',
          not miss, ['fieldFormat.js pastes %r -- not a key of fragments/record_widget.json config' % k for k in miss])
    # (d) copy-format: page widgets
    uni, typed, nested = widget_format_keys()
    widgets, views = covered_kinds()
    miss = []
    for k in sorted(uni):
        if not any(k in accepted[t] for t in accepted) and k not in header_keys:
            miss.append('widgetFormat UNIVERSAL %r -- no widget schema has it' % k)
    for t, keys in sorted(typed.items()):
        have = accepted.get(t) if t in accepted else (set(_props(_node_at('table', 'views.[].typeConfig'))) if t in views else None)
        if have is None:
            continue   # a type outside the contract: _not_covered.json speaks for it
        miss += ['widgetFormat %s pastes %r -- not a key of its schema' % (t, k) for k in sorted(keys - have)]
    for t, parents in nested.items():
        for parent, keys in parents.items():
            node = _node_at('table', 'views.[].typeConfig.' + parent) if t in views else None
            if node is None and t in accepted:
                node = (flat_nodes(t) or {}).get(parent)
            if node is None:
                for v in ('views.[].typeConfig.' + parent,):
                    try:
                        node = _node_at(t, v)
                    except KeyError:
                        node = None
            props = set((node or {}).get('properties') or {})
            miss += ['widgetFormat %s.%s pastes %r -- not a key of that object' % (t, parent, k)
                     for k in sorted(keys - props)]
    check('every key Copy format pastes onto a page widget (utils/widgetFormat.js) is in its schema', not miss, miss)
    only = {k for k, v in CELL_WRITERS.items() if v[2]}
    return {n for n in kinds_of if n[1] in only or (n[1] == 'default' and
            os.path.splitext(os.path.basename(n[0]))[0] in only)}


# ── run ──────────────────────────────────────────────────────────────────

def main():
    widgets, _views = covered_kinds()
    kinds_of = classify()
    schema = {k: flat_keys(k) for k in sorted(widgets)}
    accepted = {k: accepted_keys(k) for k in schema}
    # T2264: the PAGE TAB's settings (WidgetConfigPanel widgetType "view" ->
    # ViewConfigSections: appearance, visibility, PDF) are keys of structures/page.json
    # views[] -- reached as a shared component, so they belong in the shared union
    page_view = set(_props(b.load_schema('page')['properties']['views']['items']))
    union = set().union(*accepted.values()) | section_header_keys() | page_view
    panel_only, schema_only, bad_ex = exceptions()
    check('every $panelMirror exception carries a reason', not bad_ex, bad_ex)

    cells = check_cells_and_formats(kinds_of, accepted, section_header_keys())
    written = {}     # kind -> {key: (file, line)}; '' = shared
    for node, ks in sorted(kinds_of.items()):
        if node in cells:
            continue   # T2264: its keys land in an array element, checked above
        for key, line in writes(node).items():
            for k in (ks or {''}):
                written.setdefault(k, {}).setdefault(key, ('%s (%s)' % (rel(node[0]), node[1]), line))

    n_files = sum(1 for node in kinds_of if writes(node))
    n_keys = len({k for d in written.values() for k in d})
    check('the reader found writes (got %d keys in %d components)' % (n_keys, n_files), n_keys > 100 and n_files > 20)

    # PANEL -> SCHEMA
    missing = []
    for kind, keys in sorted(written.items()):
        allowed = union if kind == '' else accepted.get(kind, set())
        for key, (f, line) in sorted(keys.items()):
            if key in allowed or _ex_hit(panel_only, kind or '*', key):
                continue
            missing.append('PANEL->SCHEMA %s: %s line %d writes %r -- no such key in %s'
                           % (kind or 'shared', f, line, key,
                              'any widget schema or the section header' if kind == '' else 'backend/schemas/widgets/%s.json' % kind))
    check('every key a chapter writes is in its type\'s schema', not missing, missing)

    # SCHEMA -> PANEL
    orphans = []
    shared = written.get('', {})
    for kind, keys in schema.items():
        own = written.get(kind, {})
        for key, ro in sorted(keys.items()):
            if ro or key in own or key in shared or _ex_hit(schema_only, kind, key):
                continue
            orphans.append('SCHEMA->PANEL %s: schema key %r -- no chapter of this type writes it'
                           % (kind, key))
    check('every writable schema key is written by some chapter', not orphans, orphans)

    # ONE LEVEL DOWN (T2148)
    all_nodes = {k: flat_nodes(k) for k in schema}
    header_node = _props(b.load_schema('section')['properties']['header'])
    nested_seen, nested_missing = set(), []
    for node, ks in sorted(kinds_of.items()):
        found = nested_writes(node)
        if not found:
            continue
        kinds = sorted(ks) or sorted(schema)

        def nodes_for(parent):
            out = [all_nodes[k][parent] for k in kinds if k in all_nodes and parent in all_nodes[k]]
            if not ks and parent in header_node:
                out.append(header_node[parent])
            return out
        for key, (f, line) in sorted(nested_gaps(found, nodes_for).items()):
            nested_seen.add(key)
            if not any(_ex_hit(panel_only, k, key) for k in (kinds + ['*'])):
                nested_missing.append('PANEL->SCHEMA %s line %d writes %r -- a closed schema object has no such key'
                                      % (f, line, key))
    nested_missing = sorted(set(nested_missing))
    check('every nested key a chapter writes is in its closed schema object', not nested_missing, nested_missing)
    # CONTROL: the probe the audit names. A reader that finds no nested write at all
    # would pass the line above forever.
    probe = nested_gaps({('pdf', 'labelsX'): ('probe', 0)}, lambda p: [all_nodes['table'][p]])
    check('control run: a nested key missing from a closed object is DETECTED', 'pdf.labelsX' in probe)
    pdf_host = [node for node in kinds_of if 'pdf' in {p for p, _ in nested_writes(node)}]
    check('control run: the reader follows a host down to its component (pdf.enabled through PdfSettingsBlock)',
          any(('pdf', 'enabled') in nested_writes(node) for node in pdf_host), [str(n) for n in pdf_host][:5])

    # stale exceptions rot quietly: one that matches nothing any more must go
    stale = []
    for key in panel_only:
        kind, _, k = key.partition('.')
        if '.' in k:
            if k not in nested_seen:
                stale.append('$panelMirror.panelOnly %r: the schema accepts this nested key now; drop the entry' % key)
            continue
        if not any(k in d for kk, d in written.items() if kind in ('*', kk or '*')):
            stale.append('$panelMirror.panelOnly %r: no chapter writes this key any more' % key)
    for key in schema_only:
        kind, _, k = key.partition('.')
        if not any(k in schema[kk] for kk in schema if kind in ('*', kk)):
            stale.append('$panelMirror.schemaOnly %r: no schema has this key any more' % key)
    check('no stale $panelMirror exception', not stale, stale)

    print()
    if FAILS:
        print('FAILED %d:' % len(FAILS))
        for f in FAILS:
            print('  - ' + f)
        sys.exit(1)
    print('panel <-> schema mirror OK (%d types, %d keys written by %d components, %d exceptions)'
          % (len(schema), n_keys, n_files, len(panel_only) + len(schema_only)))


if __name__ == '__main__':
    main()
