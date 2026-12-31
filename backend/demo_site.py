# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2601 -- the data files of the public demo page.

The demo page (frontend/demo.html) has no server behind it: no session, no
database, no tenant. Everything it shows comes from FINISHED FILES this module
writes -- one per demo and language -- which are then served as plain files:

    <out>/index.json           the demos that are ready (the start page's tiles)
    <out>/<id>.<lang>.json     tables, sample rows and pages of one demo
    <out>/pages/<id>.html      the page itself with the share tags of one demo (write_pages)

A demo is ONE ENTRY in DEMOS below. The start page lists what index.json
holds, so a demo that is not ready is simply not written.

WHAT A PAGE OPEN TO EVERYONE MAY EXPOSE (T2593) is checked HERE, when the file
is written, not on the page: a demo is refused when it
  - has a map (map tiles would tell another company the visitor's address),
  - holds an e-mail address that does not end in .example,
  - points at another host (a remote picture or link).
The person behind "@me" is made up.

/api/templates/preview is NOT opened to visitors and is not used by the page.
"""
import datetime
import base64
import html
import json
import os
import re
import shutil
import stat
import tempfile

from . import app_templates
from . import template_compute
from . import template_files
from .atomic_json import write_json_atomic

LANGS = ('en', 'pl', 'de', 'es', 'it')

# One entry = one demo. `template` is the id of a file in app_templates/.
# `ready: False` keeps a demo off the start page until it is finished. With `beta: True` the beta
# preview (/demo-preview/ with PANEL_ENV=dev, behind the developer sign-in) shows it already: the
# public build and the LIVE preview read `ready` only (T2662).
BETA = ('beta', 'dev')
DEMOS = (
    {'id': 'rental', 'template': 'rental', 'ready': True, 'dateShift': 'weeks', 'drawing': 'rental'},
    {'id': 'property', 'template': 'property', 'ready': True, 'dateShift': 'weeks', 'drawing': 'property'},
    # open every day, so an old file follows today day by day
    {'id': 'clinic', 'template': 'clinic', 'ready': True, 'dateShift': 'days', 'drawing': 'clinic'},
    {'id': 'retreat', 'template': 'retreat', 'ready': True, 'dateShift': 'weeks', 'drawing': 'retreat'},
    {'id': 'kitchen', 'template': 'kitchen', 'ready': True, 'dateShift': 'weeks', 'drawing': 'kitchen'},
    {'id': 'production', 'template': 'production', 'ready': True, 'dateShift': 'weeks', 'drawing': 'production'},
    {'id': 'service', 'template': 'service', 'ready': True, 'dateShift': 'weeks', 'drawing': 'service'},
    # open every day
    {'id': 'warehouse', 'template': 'warehouse', 'ready': True, 'dateShift': 'days', 'drawing': 'warehouse'},
    {'id': 'construction', 'template': 'construction', 'ready': True, 'dateShift': 'days', 'drawing': 'construction'},
    {'id': 'agency', 'template': 'agency', 'ready': True, 'dateShift': 'days', 'drawing': 'agency'},
)

# The made-up person the widgets see as "me".
ME = {'name': 'Alex Morgan', 'email': 'alex.morgan@demo.example'}

_EMAIL = re.compile(r'[A-Za-z0-9._%+-]+@([A-Za-z0-9.-]+\.[A-Za-z]{2,})')
_HOST = re.compile(r'(?:https?:)?//[A-Za-z0-9.-]+', re.I)
_MAP_TYPES = {'map', 'location', 'locationmap', 'geo'}


_RESERVED = re.compile(r'@example\.(?:com|org|net)\b', re.I)


def _to_example(node, demo_id):
    """Sample addresses at the reserved example.com / .org / .net become
    <demo>.example: every address on the page then ends in .example, the one
    ending no real mailbox can have. Anything else is left alone and refused."""
    if isinstance(node, dict):
        return {k: _to_example(v, demo_id) for k, v in node.items()}
    if isinstance(node, list):
        return [_to_example(v, demo_id) for v in node]
    if isinstance(node, str) and '@' in node:
        return _RESERVED.sub(f'@{demo_id}.example', node)
    return node


def _open_lists(node, with_form=(), table=None):
    """A visitor may add and delete records: every list of the demo gets the
    two switches a designer would set in the widget's setup (and no export). The templates
    themselves leave them off (their default), so this is said here, once."""
    if isinstance(node, dict):
        table = str((node.get('shared') or {}).get('tableId') or table or '') if isinstance(node.get('shared'), dict) else table
        if node.get('type') == 'table' and isinstance(node.get('typeConfig'), dict):
            # T2593: a list whose template brings a form adds through it (the payload carries
            # recordForms); every other list gets a blank row under it, also when switched off.
            # T2742: not a list whose template leaves out the form its table has ("form": false)
            left_out = node['typeConfig'].get('allowCreateRecord') is False and table in with_form
            if not node['typeConfig'].setdefault('allowCreateRecord', False) and not left_out:
                node['typeConfig']['allowAddRow'] = True
            node['typeConfig'].setdefault('allowDelete', True)
            # an export is made by the server, and this page has none
            node['typeConfig']['allowExport'] = False
            node['typeConfig'].pop('pdf', None)
        for v in node.values():
            _open_lists(v, with_form, table)
    elif isinstance(node, list):
        for v in node:
            _open_lists(v, with_form, table)


class DemoRefused(ValueError):
    """The demo holds something a page open to everyone must not carry."""


def _walk(node, path=''):
    if isinstance(node, dict):
        for k, v in node.items():
            yield from _walk(v, f'{path}.{k}')
        yield path, node
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from _walk(v, f'{path}[{i}]')
    else:
        yield path, node


def check_public(payload):
    """Raise DemoRefused naming the first thing that may not be shown."""
    for path, node in _walk(payload):
        if isinstance(node, dict):
            kind = str(node.get('type') or '').lower()
            if kind in _MAP_TYPES and ('id' in node or 'config' in node):
                raise DemoRefused(f'a map widget at {path}: a public demo has no map')
            if node.get('location') is True:
                raise DemoRefused(f'a location field at {path}: a public demo has no map')
        elif isinstance(node, str):
            for m in _EMAIL.finditer(node):
                if not m.group(1).lower().endswith('.example'):
                    raise DemoRefused(f'address {m.group(0)!r} at {path} does not end in .example')
            if _HOST.search(node):
                raise DemoRefused(f'another host named at {path}: {node[:60]!r}')


def look_of(tpl):
    """The template's own look of the side menu, in the panel's names (the three
    the sidebar's full_config holds): globalColor, sidebarTone, accentColor.
    Only plain words pass; a template without one keeps the light default."""
    look = tpl.get('look') if isinstance(tpl.get('look'), dict) else {}
    out = {}
    for key in ('globalColor', 'accentColor'):
        if isinstance(look.get(key), str) and re.fullmatch(r'[a-z]{2,20}', look[key]):
            out[key] = look[key]
    if out.get('globalColor'):
        out['sidebarTone'] = 'dark' if look.get('sidebarTone') == 'dark' else 'tint'
    return out if out.get('globalColor') else None


_BAR = re.compile(r'<rect x="([\d.]+)mm" y="([\d.]+)mm" width="([\d.]+)mm" height="([\d.]+)mm"')
_SIZE = re.compile(r'<svg[^>]* width="([\d.]+)mm" height="([\d.]+)mm"')


def _small(uri):
    """The same bars as one path: a tenth of the size. A drawing of another build stays as it is."""
    svg = base64.b64decode(uri.partition(',')[2]).decode('utf-8', 'replace')
    size, bars = _SIZE.search(svg), _BAR.findall(svg)
    if not size or not bars:
        return uri
    n = [[f'{float(v):g}' for v in bar] for bar in bars]
    wide, high = (f'{float(v):g}' for v in size.groups())
    out = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{wide}mm" height="{high}mm" viewBox="0 0 {wide} {high}"><path fill="#fff" d="M0 0h{wide}v{high}H0z"/>'
           f'<path d="{"".join(f"M{x} {y}h{w}v{h}h-{w}z" for x, y, w, h in n)}"/></svg>')
    return 'data:image/svg+xml;base64,' + base64.b64encode(out.encode()).decode()


def drawn_codes(data):
    """{kind: {text: picture}} for every column a page draws as a barcode (T2663). The panel's server
    draws them on request; the demo page has none, so the same drawings travel with its data."""
    wanted = {}
    for _path, node in _walk(data.get('pages')):
        if not isinstance(node, dict) or not isinstance(node.get('shared'), dict):
            continue
        table = next((t for t in data['tables'] if str(t['id']) == str(node['shared'].get('tableId'))), None)
        for view in node.get('views') or [] if table else []:
            for fid, col in ((view.get('typeConfig') or {}).get('columns') or {}).items():
                title = next((f['title'] for f in table['fields'] if f['id'] == fid), None) if col.get('codeAs') else None
                if title:
                    wanted.setdefault(col['codeAs'], {}).update({str(r[title]): '' for r in table['rows'] if r.get(title)})
    out = {}
    for kind, texts in wanted.items():
        from .code_render import code_batch          # the drawing libraries, only for a demo with barcodes
        out[kind] = {c['id']: _small(c['uri']) for c in code_batch([{'id': t, 'text': t} for t in texts], kind=kind) if c.get('uri')}
    return out


def preview_compute(tpl, data, lang='en'):
    """What works out the computed cells of preview()'s rows again after a change (the public demo)."""
    ids = app_templates.preview_ids(tpl, lang)
    titles = {(t['key'], f['id']): f['title'] for t in data['tables'] for f in t['fields']}

    def id_of(tk):
        return str(ids.tables[tk])

    def title_of(tk, fk):
        return titles[tk, f'field_{ids.fields[(tk, fk)]}']
    return {'steps': template_compute.steps(ids.index, id_of, title_of, lambda o: app_templates.tr(o['label'], lang)), 'pairs': template_compute.link_pairs(ids.index, id_of, title_of)}


def build_demo(entry, lang, today):
    tpl = app_templates.load_app_template(entry['template'])
    data = _to_example(app_templates.preview(tpl, lang=lang, today=today, me=ME), entry['id'])
    data['compute'] = preview_compute(tpl, data, lang)      # T2663
    data['id'] = entry['id']
    _open_lists(data.get('pages'), {str(t.get('id')) for t in data.get('tables') or [] if t.get('recordForms')})
    data['builtOn'] = today.isoformat()
    # Sample dates are plain offsets from "today", so a page reading an old
    # file moves them by whole days. A demo whose story depends on weekdays
    # says 'weeks' in its entry.
    data['dateShift'] = entry.get('dateShift') or 'days'
    data['me'] = dict(ME)
    data['look'] = look_of(tpl)
    codes = drawn_codes(data)
    if codes:
        data['codes'] = codes
    check_public(data)
    return data


def demo_films():
    """{demo id: {youtube, length, title}}: the public films of docs_site/films.json named demo-<id> (T2746).
    demo-bookings and demo-field show three demos each, so they belong to no tile."""
    try:
        from docs_site import films
    except ImportError:            # a copy of the panel without the documentation
        return {}
    return {name[len('demo-'):]: {key: film[key] for key in ('youtube', 'length', 'title')}
            for name, film in films.shown(films.load(), preview=False).items() if name.startswith('demo-')}


def build_index(entries, today):
    demos, films = [], demo_films()
    for e in entries:
        tpl = app_templates.load_app_template(e['template'])
        cards = {lang: app_templates.card(tpl, lang) for lang in LANGS}
        demos.append({
            'id': e['id'], 'icon': cards['en']['icon'], 'drawing': e.get('drawing') or '',
            'label': {lang: cards[lang]['label'] for lang in LANGS},
            'description': {lang: cards[lang]['description'] for lang in LANGS},
            'pages': cards['en']['creates']['pages'], 'tables': cards['en']['creates']['tables'],
            **({'film': films[e['id']]} if e['id'] in films else {}),
        })
    return {'builtOn': today.isoformat(), 'source': _source_stamp(), 'langs': list(LANGS), 'demos': demos}


# T2594: what a chat shows next to a link to the demos. Its bot reads the HTML and runs no script, so the
# tags of the start page stand in frontend/demo.html (between the markers) and each demo has a page of its
# own that differs in these tags and in <title>. English only: the address of a demo names no language.
SITE = 'https://edablo.com/'
SHARE_ALT = "edablo: build your company's panel with your own AI. Next to it a board of rental bookings with pictures of the machines."
START = {'title': 'Try edablo on a ready example', 'url': SITE + 'demo/',
         'description': 'Pick a kind of business and click through it in your browser, without an account. '
                        'Your changes are gone when you reload the page.'}
_SHARE = re.compile(r'<!-- share:start.*?<!-- share:end -->', re.S)
_TITLE = re.compile(r'<title>.*?</title>', re.S)


def share_tags(page):
    """The block between the markers, for {'title', 'description', 'url'}."""
    image = SITE + 'img/share.png'
    title, text, alt = (html.escape(t) for t in (page['title'], page['description'], SHARE_ALT))
    tags = [('property', 'og:type', 'website'), ('property', 'og:site_name', 'edablo'), ('property', 'og:title', title),
            ('property', 'og:description', text), ('property', 'og:url', page['url']), ('property', 'og:image', image),
            ('property', 'og:image:width', 1200), ('property', 'og:image:height', 630), ('property', 'og:image:alt', alt),
            ('name', 'description', text), ('name', 'twitter:card', 'summary_large_image'), ('name', 'twitter:title', title),
            ('name', 'twitter:description', text), ('name', 'twitter:image', image), ('name', 'twitter:image:alt', alt)]
    return '\n    '.join(['<!-- share:start (the words: backend/demo_site.py) -->',
                         *(f'<meta {kind}="{key}" content="{value}" />' for kind, key, value in tags),
                         '<!-- share:end -->'])


def demo_page(page, demo_id):
    """The HTML of the demo page as the address of one demo gets it. An id that is no ready demo, or a page
    without the markers: the page as it is, with the tags of the start page."""
    entry = next((e for e in DEMOS if e['id'] == demo_id and e.get('ready')), None)
    if not entry or len(_SHARE.findall(page)) != 1:
        return page
    card = app_templates.card(app_templates.load_app_template(entry['template']), 'en')
    title = f"{card['label']} - edablo demo"
    tags = share_tags({'title': title, 'description': card['description'],
                       'url': f'{SITE}demo/{demo_id}'})
    page = _SHARE.sub(lambda _: tags, page)
    return _TITLE.sub(lambda _: f'<title>{html.escape(title)}</title>', page, count=1)


def write_pages(page_file, out_dir, ids):
    """<out>/pages/<id>.html from the built page. Returns the ids written."""
    with open(page_file, encoding='utf-8') as handle:
        page = handle.read()
    folder = os.path.join(out_dir, 'pages')
    os.makedirs(folder, exist_ok=True)
    written = []
    for demo_id in ids:
        own = demo_page(page, demo_id)
        if own != page:
            with open(os.path.join(folder, f'{demo_id}.html'), 'w', encoding='utf-8') as handle:
                handle.write(own)
            written.append(demo_id)
    return written


def _write(path, data):
    write_json_atomic(path, data, ensure_ascii=False, separators=(',', ':'))


def build(out_dir, today=None, demos=DEMOS):
    """Write every ready demo into out_dir. A refused demo is left out of the
    index (and reported), the others are still written. Returns
    {'written': [ids], 'refused': {id: reason}}."""
    today = today or datetime.date.today()
    os.makedirs(out_dir, exist_ok=True)
    written, refused = [], {}
    for entry in demos:
        if not entry.get('ready'):
            continue
        try:
            files = {lang: build_demo(entry, lang, today) for lang in LANGS}
        except (DemoRefused, app_templates.AppTemplateError, KeyError, ValueError, OSError) as exc:
            refused[entry['id']] = str(exc)
            continue
        for lang, data in files.items():
            _write(os.path.join(out_dir, f"{entry['id']}.{lang}.json"), data)
        copy_files(entry['template'], out_dir)
        written.append(entry)
    _write(os.path.join(out_dir, 'index.json'), build_index(written, today))
    return {'written': [e['id'] for e in written], 'refused': refused}


def copy_files(template_id, out_dir):
    """The template's pictures as plain files: <out>/files/<template>/<name>. The
    page asks for them there instead of the panel's file routes. Only names the
    engine itself accepts (template_files.path)."""
    src = os.path.join(template_files.FILES_DIR, template_id)
    if not os.path.isdir(src):
        return 0
    dst = os.path.join(out_dir, 'files', template_id)
    os.makedirs(dst, exist_ok=True)
    n = 0
    for name in sorted(os.listdir(src)):
        path = template_files.path(template_id, name)
        if path:
            shutil.copyfile(path, os.path.join(dst, name))
            n += 1
    return n


def _source_stamp():
    """Changes whenever a template, a page template or this builder changes, so
    a deploy during the day is followed by fresh files."""
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    newest = 0.0
    for folder in ('app_templates', 'templates', 'backend', 'docs_site'):
        base = os.path.join(root, folder)
        try:
            names = [n for n in os.listdir(base) if n.endswith(('.json', '.py'))]
        except OSError:
            continue
        for n in names:
            newest = max(newest, os.path.getmtime(os.path.join(base, n)))
    return f'{newest:.0f}'


def preview_demos(tag):
    """What the preview shows: the ready demos, and on beta those marked for it as well."""
    return [{**d, 'ready': bool(d.get('ready') or (tag in BETA and d.get('beta')))} for d in DEMOS]


def fresh_dir(tag='beta', today=None):
    """A folder holding today's files, built on first use each day (the beta
    preview has no nightly job)."""
    today = today or datetime.date.today()
    out = os.path.join(tempfile.gettempdir(), f'edablo_demo_{tag}_{os.getuid()}')
    try:
        os.mkdir(out, 0o700)
    except FileExistsError:
        have = os.lstat(out)
        if not stat.S_ISDIR(have.st_mode) or have.st_uid != os.getuid():      # T2734: not ours
            out = tempfile.mkdtemp(prefix='edablo_demo_')
    try:
        with open(os.path.join(out, 'index.json'), encoding='utf-8') as handle:
            index = json.load(handle)
            if index.get('builtOn') == today.isoformat() and index.get('source') == _source_stamp():
                return out
    except (OSError, ValueError):
        pass   # no folder yet, or a half-written one: build it
    build(out, today, preview_demos(tag))
    return out
