# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/ai_docs.py
# T2070 (AI Builder B) -- the documentation an OUTSIDE model reads before it
# proposes a change to a tenant's structure or interface.
#
# Reader: the customer's own Claude, through the EDABLO connector (T2072 D
# serves these as MCP resources), and later the in-panel assistant (T2075 G).
# Neither has the repo, so these files are the whole of what it knows about
# the product. That is why they live next to the code that defines the
# shapes, and why a test (test_ai_docs_coverage.py) fails when the widget
# registry grows a type nobody described.
#
# One file per resource, in backend/ai_docs/, each carrying:
#   * a frontmatter block: resource URI, title, version, date (+ optional aliases);
#   * an "## English" and a "## Polski" section -- the connector serves either
#     language or both (customers write German and Polish, testers English).
#
# What is written by hand and what is not (the ticket's "B must not become a
# second copy of A"): the prose here says WHEN and WHY to use a thing; the
# config keys and their meaning come from the builder schema (T2069 A,
# backend/builder_schema.py) and are appended to a widget resource at read
# time; the full JSON Schema is served as edablo://docs/widgets/<type>/schema. Until A ships, a widget resource is served without that appendix --
# and says so, rather than pretending the prose is the contract.
#
# PURE: stdlib only, no DB, no HTTP.

import json
import os
import re

DOCS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'ai_docs')
URI_PREFIX = 'edablo://docs/'
LANGS = ('en', 'pl')
_SECTION_HEADING = {'en': '## English', 'pl': '## Polski'}

_FRONT = re.compile(r'\A---\n(.*?)\n---\n', re.S)


def _parse(path):
    """(meta dict, {'en': text, 'pl': text}) for one doc file. Raises ValueError
    with the file name when the shape is wrong -- the coverage test calls this
    on every file, so a malformed doc fails CI instead of being served half."""
    with open(path, encoding='utf-8') as f:
        raw = f.read()
    m = _FRONT.match(raw)
    if not m:
        raise ValueError(f'{os.path.relpath(path, DOCS_DIR)}: no frontmatter block')
    meta = {}
    for line in m.group(1).splitlines():
        if ':' not in line:
            continue
        k, v = line.split(':', 1)
        meta[k.strip()] = v.strip()
    if 'aliases' in meta:
        meta['aliases'] = [a.strip() for a in meta['aliases'].split(',') if a.strip()]
    body = raw[m.end():]
    sections = {}
    for lang in LANGS:
        head = _SECTION_HEADING[lang]
        start = body.find(head + '\n')
        if start < 0:
            raise ValueError(f'{os.path.relpath(path, DOCS_DIR)}: missing "{head}"')
        start += len(head) + 1
        # a language section runs to the next language heading or to the end
        ends = [body.find(_SECTION_HEADING[o] + '\n', start) for o in LANGS if o != lang]
        ends = [e for e in ends if e >= 0]
        sections[lang] = body[start:min(ends) if ends else len(body)].strip()
    return meta, sections


def doc_files():
    """Every doc file, relative to DOCS_DIR, in a stable order."""
    out = []
    for base, _dirs, files in os.walk(DOCS_DIR):
        for name in files:
            if name.endswith('.md') and name != 'README.md':
                out.append(os.path.relpath(os.path.join(base, name), DOCS_DIR))
    return sorted(out)


def _index():
    """{uri: (relpath, meta, sections)} -- read fresh on every call; the set is
    small and a stale cache would serve yesterday's wording after a deploy."""
    idx = {}
    for rel in doc_files():
        meta, sections = _parse(os.path.join(DOCS_DIR, rel))
        uri = meta.get('resource')
        if not uri:
            raise ValueError(f'{rel}: frontmatter has no resource URI')
        if uri in idx:
            raise ValueError(f'{rel}: resource {uri} is also declared by {idx[uri][0]}')
        idx[uri] = (rel, meta, sections)
    return idx


def list_resources():
    """[{uri, title, version, date}] -- what a connector lists to the model. Each
    widget the builder schema covers adds its `/schema` resource, dated by the
    widget document it belongs to."""
    out = []
    for uri, (_rel, meta, _s) in sorted(_index().items()):
        row = {'uri': uri, 'title': meta.get('title', ''), 'version': meta.get('version', ''),
               'date': meta.get('date', '')}
        out.append(row)
        wtype = uri[len(URI_PREFIX + 'widgets/'):] if uri.startswith(URI_PREFIX + 'widgets/') else None
        if wtype and wtype in _schema_kinds():
            out.append(dict(row, uri=uri + '/schema', title=row['title'] + ' - JSON Schema'))
    return out


def widget_doc_types():
    """{widget type: uri} including aliases, for the registry coverage check."""
    out = {}
    for uri, (_rel, meta, _s) in _index().items():
        if not uri.startswith(URI_PREFIX + 'widgets/'):
            continue
        wtype = uri[len(URI_PREFIX + 'widgets/'):]
        out[wtype] = uri
        for alias in meta.get('aliases', []):
            out[alias] = uri
    return out


def _builder():
    """backend.builder_schema (T2069 A), or None on a tree without it."""
    try:
        from . import builder_schema
    except ImportError:
        return None
    return builder_schema


def _schema_kinds():
    """Widget types the builder schema covers -- each gets a `/schema` resource."""
    b = _builder()
    return sorted(b.widget_kinds()) if b else []


def _schema_appendix(wtype, lang):
    """The builder-schema part of a widget resource: one line per key the AI MAY
    write (read-only keys are left out -- listing them would invite them), and a
    pointer to the full JSON Schema, which is its own resource because it runs to
    tens of kilobytes per type. None when A has no schema for this type, in which
    case the caller states that the contract is missing."""
    b = _builder()
    if b is None or wtype not in _schema_kinds():
        return None
    rows = [r for r in b.key_dictionary() if r.get('kind') == wtype and not r.get('readOnly')]
    text_key = 'en' if lang == 'en' else 'pl'
    head = '### Config keys' if lang == 'en' else '### Klucze configu'
    lines = [head, '']
    seen = set()
    for r in rows:
        # a fragment (a filter tree, a colour rule) recurs under many parents
        # with the same meaning; list it where it first appears, once
        same = (r['path'].rsplit('.', 1)[-1], r.get('en'))
        if same in seen:
            continue
        seen.add(same)
        lines.append(f"- `{r['path']}` -- {r.get(text_key) or r.get('en', '')}")
    lines += ['', ('A key that appears again under another parent (a filter inside a button, a tab '
                   'or a colour rule) means the same there and is listed once.' if lang == 'en' else
                   'Klucz, który powtarza się pod innym rodzicem (filtr w przycisku, zakładce albo '
                   'regule koloru), znaczy tam to samo i jest wypisany raz.')]
    uri = f'{URI_PREFIX}widgets/{wtype}/schema'
    lines += ['', (f'Full JSON Schema (what the server validates against): `{uri}`' if lang == 'en'
                   else f'Pełny JSON Schema (według niego waliduje serwer): `{uri}`')]
    return '\n'.join(lines)


def read_schema(wtype):
    """The compact JSON Schema of one widget type (the `/schema` resource)."""
    b = _builder()
    if b is None or wtype not in _schema_kinds():
        raise KeyError(f'{URI_PREFIX}widgets/{wtype}/schema')
    return json.dumps(b.load_schema(wtype), ensure_ascii=False, separators=(',', ':')) + '\n'


def read_resource(uri, lang=None):
    """The text a connector returns for one resource. `lang` 'en' / 'pl' picks a
    language; None returns both. Raises KeyError for an unknown URI."""
    if uri.startswith(URI_PREFIX + 'widgets/') and uri.endswith('/schema'):
        return read_schema(uri[len(URI_PREFIX + 'widgets/'):-len('/schema')])
    rel, meta, sections = _index()[uri]
    langs = [lang] if lang in LANGS else list(LANGS)
    parts = [f"# {meta.get('title', uri)}",
             f"Version {meta.get('version', '?')} · {meta.get('date', '?')} · {uri}"]
    wtype = uri[len(URI_PREFIX + 'widgets/'):] if uri.startswith(URI_PREFIX + 'widgets/') else None
    for lg in langs:
        parts.append(_SECTION_HEADING[lg] + '\n\n' + sections[lg])
        if wtype:
            appendix = _schema_appendix(wtype, lg)
            if appendix is None:
                parts.append('_The config schema for this widget is not published yet; '
                             'do not propose a config for it._' if lg == 'en' else
                             '_Schemat configu tego widgetu nie jest jeszcze opublikowany; '
                             'nie proponuj dla niego configu._')
            else:
                parts.append(appendix)
    if meta.get('include'):
        # a JSON companion (the golden examples) served verbatim after the prose,
        # so the model reads the SAME file the evals test against
        with open(os.path.join(DOCS_DIR, os.path.dirname(rel), meta['include']), encoding='utf-8') as f:
            parts.append('```json\n' + f.read().strip() + '\n```')
    return '\n\n'.join(parts) + '\n'
