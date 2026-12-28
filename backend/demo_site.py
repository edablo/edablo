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
import html
import json
import os
import re
import shutil
import tempfile

from . import app_templates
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
    {'id': 'service', 'template': 'service', 'ready': False, 'beta': True, 'dateShift': 'weeks', 'drawing': 'service'},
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


def _open_lists(node):
    """A visitor may add and delete records: every list of the demo gets the
    two switches a designer would set in the widget's setup (and no export). The templates
    themselves leave them off (their default), so this is said here, once."""
    if isinstance(node, dict):
        if node.get('type') == 'table' and isinstance(node.get('typeConfig'), dict):
            # T2593: a list whose template brings a form adds through it (the payload carries
            # recordForms); every other list gets a blank row under it, also when switched off
            if not node['typeConfig'].setdefault('allowCreateRecord', False):
                node['typeConfig']['allowAddRow'] = True
            node['typeConfig'].setdefault('allowDelete', True)
            # an export is made by the server, and this page has none
            node['typeConfig']['allowExport'] = False
            node['typeConfig'].pop('pdf', None)
        for v in node.values():
            _open_lists(v)
    elif isinstance(node, list):
        for v in node:
            _open_lists(v)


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


def build_demo(entry, lang, today):
    tpl = app_templates.load_app_template(entry['template'])
    data = _to_example(app_templates.preview(tpl, lang=lang, today=today, me=ME), entry['id'])
    data['id'] = entry['id']
    _open_lists(data.get('pages'))
    data['builtOn'] = today.isoformat()
    # Sample dates are plain offsets from "today", so a page reading an old
    # file moves them by whole days. A demo whose story depends on weekdays
    # says 'weeks' in its entry.
    data['dateShift'] = entry.get('dateShift') or 'days'
    data['me'] = dict(ME)
    data['look'] = look_of(tpl)
    check_public(data)
    return data


def build_index(entries, today):
    demos = []
    for e in entries:
        tpl = app_templates.load_app_template(e['template'])
        cards = {lang: app_templates.card(tpl, lang) for lang in LANGS}
        demos.append({
            'id': e['id'], 'icon': cards['en']['icon'], 'drawing': e.get('drawing') or '',
            'label': {lang: cards[lang]['label'] for lang in LANGS},
            'description': {lang: cards[lang]['description'] for lang in LANGS},
            'pages': cards['en']['creates']['pages'], 'tables': cards['en']['creates']['tables'],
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
    for folder in ('app_templates', 'templates', 'backend'):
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
        with open(os.path.join(out, 'index.json'), encoding='utf-8') as handle:
            index = json.load(handle)
            if index.get('builtOn') == today.isoformat() and index.get('source') == _source_stamp():
                return out
    except (OSError, ValueError):
        pass   # no folder yet, or a half-written one: build it
    build(out, today, preview_demos(tag))
    return out
