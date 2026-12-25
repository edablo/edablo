# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2601 -- the data files of the public demo page.

The demo page (frontend/demo.html) has no server behind it: no session, no
database, no tenant. Everything it shows comes from FINISHED FILES this module
writes -- one per demo and language -- which are then served as plain files:

    <out>/index.json           the demos that are ready (the start page's tiles)
    <out>/<id>.<lang>.json     tables, sample rows and pages of one demo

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
import json
import os
import re
import tempfile

from . import app_templates
from .atomic_json import write_json_atomic

LANGS = ('en', 'pl', 'de', 'es', 'it')

# One entry = one demo. `template` is the id of a file in app_templates/.
# `ready: False` keeps a demo off the start page until it is finished.
DEMOS = (
    {'id': 'rental', 'template': 'rental', 'ready': True, 'dateShift': 'weeks', 'drawing': 'rental'},
    {'id': 'property', 'template': 'property', 'ready': True, 'drawing': 'property'},
    # its story follows the weekdays, so an old file moves by whole weeks
    {'id': 'clinic', 'template': 'clinic', 'ready': True, 'dateShift': 'weeks', 'drawing': 'clinic'},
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
    return {'builtOn': today.isoformat(), 'langs': list(LANGS), 'demos': demos}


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
        written.append(entry)
    _write(os.path.join(out_dir, 'index.json'), build_index(written, today))
    return {'written': [e['id'] for e in written], 'refused': refused}


def fresh_dir(tag='beta', today=None):
    """A folder holding today's files, built on first use each day (the beta
    preview has no nightly job)."""
    today = today or datetime.date.today()
    out = os.path.join(tempfile.gettempdir(), f'edablo_demo_{tag}_{os.getuid()}')
    try:
        with open(os.path.join(out, 'index.json'), encoding='utf-8') as handle:
            if json.load(handle).get('builtOn') == today.isoformat():
                return out
    except (OSError, ValueError):
        pass   # no folder yet, or a half-written one: build it
    build(out, today)
    return out
