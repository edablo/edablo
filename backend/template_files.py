# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/template_files.py -- T2593 E3: pictures and documents of an app template.
#
# They lie next to the template: app_templates/files/<template id>/<file name>. A row
# names them in a field of type "file" ("photo": "room-1.jpg", or a list), a page or a
# card as {{file:room-1.jpg}}. A file that is not there yet leaves the field empty, so a
# template can be written before its pictures exist.
#
# Apply uploads each file once (Baserow keeps ONE copy of equal bytes, however often a
# template is installed). The preview installs nothing: there a file has the name
# tplfile.<template id>.<file name>, which the panel's own file routes answer from this
# folder. These files are part of the product, the same for everybody: no tenant data.

import mimetypes
import os
import re

FILES_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'app_templates', 'files')
PREFIX = 'tplfile.'
MAX_FILES, MAX_BYTES, MAX_ONE = 60, 6_000_000, 400_000
NAME = re.compile(r'[a-z0-9][a-z0-9-]{0,80}\.(?:jpg|png|webp|pdf|csv)\Z')
_TEMPLATE = re.compile(r'[a-z0-9][a-z0-9_-]{0,63}\Z')
_REF = re.compile(r'\{\{file:([^{}]*)\}\}')


def names(value):
    """A file value of a row as a list of names; {language: name} names one file per language (T2626)."""
    if isinstance(value, dict):
        return list(value.values())
    return list(value) if isinstance(value, list) else [] if value in (None, '') else [value]


def path(template_id, name):
    """Where the file lies, or None: a bad name, or a file that is not there."""
    if not (_TEMPLATE.match(str(template_id)) and NAME.match(str(name))):
        return None
    p = os.path.join(FILES_DIR, template_id, name)
    return p if os.path.isfile(p) else None


def _strings(node):
    if isinstance(node, str):
        yield node
    elif isinstance(node, (dict, list)):
        for v in node.values() if isinstance(node, dict) else node:
            yield from _strings(v)


def used(tpl, index, with_rows=True):
    """Every file name the template uses, in order, each once."""
    out = {}
    for t in tpl.get('tables') or [] if with_rows else []:
        cols = [k for k, spec in (index.get(t['key']) or {}).items() if spec.get('type') == 'file']
        for row in t.get('rows') or [] if cols else []:
            for k in cols:
                out.update(dict.fromkeys(names(row.get(k))))
    for part in ('pages', 'cards', 'forms'):
        for text in _strings(tpl.get(part)):
            out.update(dict.fromkeys(_REF.findall(text)))
    return list(out)


def problems(tpl, index):
    """What is wrong with the files; one that is missing is not a problem (see missing)."""
    out, total, wanted = [], 0, used(tpl, index)
    out += [f'"{n}" is not a file name of a template (small letters, digits, "-"; jpg, png, webp, pdf, csv)'
            for n in wanted if not NAME.match(str(n))]
    for n in wanted:
        p = path(tpl.get('id'), n)
        size = os.path.getsize(p) if p else 0
        total += size
        if size > MAX_ONE:
            out.append(f'file "{n}" has {size // 1000} kB, the limit is {MAX_ONE // 1000}')
    if len(wanted) > MAX_FILES or total > MAX_BYTES:
        out.append(f'{len(wanted)} files with {total // 1000} kB: the limits are {MAX_FILES} and {MAX_BYTES // 1000}')
    return out


def missing(tpl, index):
    return [n for n in used(tpl, index) if not path(tpl.get('id'), n)]


def mime(name):
    return mimetypes.guess_type(name)[0] or 'application/octet-stream'


def preview_name(template_id, name):
    return f'{PREFIX}{template_id}.{name}' if path(template_id, name) else ''


def preview_cell(template_id, value):
    """A file cell in the shape the panel's rows endpoint answers."""
    out = []
    for n in names(value):
        p = path(template_id, n)
        if p:
            out.append({'name': preview_name(template_id, n), 'visible_name': n, 'size': os.path.getsize(p),
                        'mime_type': mime(n), 'is_image': mime(n).startswith('image/')})
    return out


def answer(name):
    """The response of a file route for a preview name; None = an ordinary file."""
    if not str(name or '').startswith(PREFIX):
        return None
    from fastapi import HTTPException
    from fastapi.responses import FileResponse
    template_id, _, file = name[len(PREFIX):].partition('.')
    p = path(template_id, file)
    if not p:
        raise HTTPException(404, 'No such template file')
    return FileResponse(p, media_type=mime(file), content_disposition_type='inline', filename=file,
                        headers={'Cache-Control': 'private, max-age=3600', 'X-Content-Type-Options': 'nosniff'})
