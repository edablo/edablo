# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/action_url.py -- T1956: an "Open URL" button whose address comes from the RECORD.
#
# Until T1956 the url action carried one static address. A BOM card needs a button
# that opens the element's PROJECT card ("Zmien sciezki projektu"), and the address
# differs per record -- Airtable had it as a field "url do danych projektu", and
# 860 field_11324 already computes it. Two shapes, both resolved HERE, on the server,
# from the row the button sits on (same trust model as the static url: the client
# never sends the address, only names the record):
#
#   urlSource 'field'     -- urlFieldId: a URL/text/formula field whose value IS the url
#   urlSource 'template'  -- urlTemplate: 'https://.../r/857/{field_9085}/rl_default'
#                            {field_N} is replaced by the cell's value, URL-encoded
#   urlSection (optional) -- appended as ?section=<id>: the card opens at that
#                            section (RecordHostStack reads it, T248 machinery)
#
# Only http(s) survives, exactly like the static url. The row is read through the
# ordinary scoped read (get_table_record), so a row the caller may not see is a 404.
import re
from urllib.parse import quote

from fastapi import HTTPException

URL_SOURCES = ('static', 'field', 'template')
_PLACEHOLDER = re.compile(r'\{(field_\d+)\}')
_SECTION_ID = re.compile(r'^[A-Za-z0-9_-]{1,80}$')


def cell_text(v):
    """A grid cell as the text a url would carry. A link cell is a list of
    {id, value}: its first ROW ID (a url names records by id). A select is a dict:
    its label. Empty -> ''."""
    if isinstance(v, list):
        if not v:
            return ''
        first = v[0]
        if isinstance(first, dict):
            return str(first.get('id', first.get('value', '')))
        return str(first)
    if isinstance(v, dict):
        return str(v.get('value', v.get('id', '')))
    return '' if v is None else str(v).strip()


def with_section(url, section):
    if not section:
        return url
    if not _SECTION_ID.match(str(section)):
        raise HTTPException(status_code=400, detail='Invalid section id on this button')
    return url + ('&' if '?' in url else '?') + 'section=' + quote(str(section), safe='')


def resolve_url(action, row, id_to_title):
    """The address for a 'field' / 'template' url action, from `row` (keyed by field
    title) and `id_to_title` ({int field id: title}). Refuses (422) a field that is
    no longer in the table and an empty result -- a button that opens nothing must
    say so rather than open about:blank."""
    src = action.get('urlSource') or 'static'

    def title_of(token):
        try:
            fid = int(str(token).replace('field_', ''))
        except (TypeError, ValueError):
            fid = None
        t = id_to_title.get(fid)
        if t is None:
            raise HTTPException(status_code=422, detail={
                'error': 'This button names a field that is no longer in the table', 'fields': [str(token)]})
        return t

    if src == 'field':
        url = cell_text(row.get(title_of(action.get('urlFieldId'))))
    elif src == 'template':
        tpl = str(action.get('urlTemplate') or '')
        url = _PLACEHOLDER.sub(lambda m: quote(cell_text(row.get(title_of(m.group(1)))), safe=''), tpl)
    else:
        raise HTTPException(status_code=400, detail='Unknown url source')
    if not url:
        raise HTTPException(status_code=422, detail='This record has no address for this button')
    return with_section(url, action.get('urlSection'))
