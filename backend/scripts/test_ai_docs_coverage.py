#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2070 (AI Builder B): the AI documentation cannot fall behind the product.

backend/ai_docs/ is what an OUTSIDE model (the customer's Claude through the
EDABLO connector) knows about EDABLO. Nobody notices a missing page of it: the
model does not complain, it guesses -- and a guessed widget config is exactly
what the Proposal contract then has to refuse. So the gaps are made loud here:

  1. every widget type in frontend/src/widgets/registry.js has a document
     (directly or as an alias), and no document describes a type that is not
     registered -- the message names the type and the direction;
  2. every widget the builder schema covers (T2069 A, backend/schemas/widgets/)
     has a document -- checked once that directory exists;
  3. every document carries a version and a date, and both languages;
  4. every industry pattern names a template that exists, renders and passes
     validate_page_config, and lists questions to ask in both languages;
  5. nothing in the documents, the golden examples or the pattern templates
     looks like a tenant identity, an account or a secret.

Pure stdlib + backend modules that need no DB.
Run: python3 backend/scripts/test_ai_docs_coverage.py   (exit 0 = all passed).
"""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend import ai_docs                                    # noqa: E402
from backend import page_templates                             # noqa: E402
from backend.pageconfig_schema import validate_page_config     # noqa: E402

REGISTRY = os.path.join(ROOT, 'frontend', 'src', 'widgets', 'registry.js')
SCHEMA_WIDGETS = os.path.join(ROOT, 'backend', 'schemas', 'widgets')

FAILS = []


def check(name, cond, detail=''):
    print(('PASS ' if cond else 'FAIL ') + name + (('  -- ' + detail) if (detail and not cond) else ''))
    if not cond:
        FAILS.append(name)


def registry_types():
    """Keys of WIDGET_REGISTRY: the object literal's top-level keys plus the
    `WIDGET_REGISTRY.<type> = ...` assignments after it. Read as text -- the
    file imports JSX components and cannot be evaluated here."""
    src = open(REGISTRY, encoding='utf-8').read()
    start = src.index('export const WIDGET_REGISTRY = {')
    body, depth, i = [], 0, src.index('{', start)
    for i in range(i, len(src)):
        ch = src[i]
        if ch == '{':
            depth += 1
        elif ch == '}':
            depth -= 1
            if depth == 0:
                break
        if depth == 1:
            body.append(ch)
    top = ''.join(body)
    types = set(re.findall(r'^\s{2}([a-z_]+)\s*:\s*\{', src[start:i], re.M))
    # only depth-1 keys: re-check against the depth-1 text (nested keys never
    # start a line with two spaces of indent followed by `name: {` at depth 1)
    types = {t for t in types if re.search(r'(^|\n)\s*' + t + r'\s*:', top)}
    types |= set(re.findall(r'^WIDGET_REGISTRY\.([a-z_]+)\s*=', src, re.M))
    return types


# ── 1. registry <-> documents ─────────────────────────────────────────────
reg = registry_types()
check('registry parsed (expected at least the 18 known types)', len(reg) >= 18, sorted(reg))
docs = ai_docs.widget_doc_types()
for t in sorted(reg - set(docs)):
    check('widget type "%s" is in registry.js but has NO document in backend/ai_docs/widgets/' % t, False)
for t in sorted(set(docs) - reg):
    check('document for widget "%s" exists but registry.js has NO such type' % t, False)
check('every registered widget type has a document (%d types)' % len(reg), reg <= set(docs))

# ── 2. builder schema (A) -> documents ────────────────────────────────────
if os.path.isdir(SCHEMA_WIDGETS):
    kinds = {n[:-5] for n in os.listdir(SCHEMA_WIDGETS) if n.endswith('.json') and not n.startswith('_')}
    for k in sorted(kinds - set(docs)):
        check('builder schema "%s" has NO document in backend/ai_docs/widgets/' % k, False)
    check('every builder schema has a document (%d schemas)' % len(kinds), kinds <= set(docs))
else:
    print('NOTE builder schema directory not on this tree yet (T2069); check 2 starts when it lands')

# ── 3. every document: frontmatter, both languages, readable ──────────────
REQUIRED = ['edablo://docs/concepts', 'edablo://docs/intents', 'edablo://docs/examples',
            'edablo://docs/patterns/catering', 'edablo://docs/patterns/service',
            'edablo://docs/patterns/warehouse']
resources = {r['uri']: r for r in ai_docs.list_resources()}
for uri in REQUIRED:
    check('resource %s exists' % uri, uri in resources)
for uri, r in sorted(resources.items()):
    check('%s has a version (N.N)' % uri, bool(re.fullmatch(r'\d+\.\d+', r['version'])), r['version'])
    check('%s has a date (YYYY-MM-DD)' % uri, bool(re.fullmatch(r'\d{4}-\d{2}-\d{2}', r['date'])), r['date'])
    check('%s has a title' % uri, bool(r['title']))
    for lang in ai_docs.LANGS:
        try:
            text = ai_docs.read_resource(uri, lang)
            ok = len(text) > 200
        except Exception as e:      # noqa: BLE001 -- reported as the failure itself
            ok, text = False, str(e)
        check('%s reads in %s' % (uri, lang), ok, text[:120])

# ── 4. industry patterns -> templates ─────────────────────────────────────
for uri in [u for u in resources if u.startswith('edablo://docs/patterns/')]:
    rel, meta, sections = ai_docs._index()[uri]
    tid = meta.get('template')
    tpl = page_templates.load_template(tid) if tid else None
    check('%s names a template that exists (%s)' % (uri, tid), tpl is not None)
    if tpl:
        keys = [r['key'] for r in tpl.get('requires', [])]
        mapping = {'tables': {k: 900 + i for i, k in enumerate(keys)
                              if any(r['key'] == k and r['kind'] == 'table' for r in tpl['requires'])},
                   'fields': {k: 100 + i for i, k in enumerate(keys)
                              if any(r['key'] == k and r['kind'] == 'field' for r in tpl['requires'])}}
        cfg = page_templates.render(tpl, mapping)
        cfg['pageId'] = 'x'
        errs = validate_page_config(cfg)
        check('%s: template %s renders to a valid page' % (uri, tid), errs == [], errs)
        check('%s: template %s leaves no placeholder' % (uri, tid), '{{' not in json.dumps(cfg))
    check('%s lists questions to ask (EN)' % uri, '### Questions to ask' in sections['en'])
    check('%s lists questions to ask (PL)' % uri, '### Pytania' in sections['pl'])

# ── 5. no tenant identity, account or secret ──────────────────────────────
FORBIDDEN = [
    ('an e-mail address', re.compile(r'[\w.+-]+@[\w-]+\.[\w.]+')),
    ('the word token', re.compile(r'\btoken\b', re.I)),
    ('a Baserow app id', re.compile(r'\bapp\s*2\d\d\b', re.I)),
    ('a Baserow workspace id', re.compile(r'\bws\s*1\d\d\b', re.I)),
    ('an Airtable record id', re.compile(r'\brec[A-Za-z0-9]{14}\b')),
    ('a tenant host', re.compile(r'\b[\w-]+\.edablo\.com\b', re.I)),
    ('a customer tenant name', re.compile(r'\b(northwind|wingtip|mk\s*katering)\b', re.I)),
]
scan = [os.path.join(ai_docs.DOCS_DIR, rel) for rel in ai_docs.doc_files()]
scan += [os.path.join(ai_docs.DOCS_DIR, 'examples.json')]
for uri in resources:
    if uri.startswith('edablo://docs/patterns/'):
        tid = ai_docs._index()[uri][1].get('template')
        if tid:
            scan.append(os.path.join(page_templates.TEMPLATES_DIR, tid + '.json'))
for path in scan:
    text = open(path, encoding='utf-8').read()
    for what, rx in FORBIDDEN:
        m = rx.search(text)
        check('%s contains no %s' % (os.path.relpath(path, ROOT), what), m is None,
              m.group(0) if m else '')

print()
if FAILS:
    print('FAILED %d:' % len(FAILS))
    for f in FAILS:
        print('  - ' + f)
    sys.exit(1)
print('ai docs coverage passed (%d resources, %d widget types)' % (len(resources), len(reg)))
